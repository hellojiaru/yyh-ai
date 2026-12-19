"""Zero-Dependency Local HTTP & Agent-First REST API Server for YYH HD Pack Studio.

Serves:
  - Visual Web IDE frontend (`hd_studio/web/`: `/`, `/style.css`, `/app.js`)
  - Full Agent-First REST API (`/api/v1/*`) with CORS, OpenAPI 3.1 (`/api/v1/openapi.json`),
    and Agent Quickstart Guide (`/api/v1/agent-guide`)
  - Exclusive Windows port binding (`SO_EXCLUSIVEADDRUSE`) + auto free-port probing (default 19945).
"""
from __future__ import annotations

import base64
import json
import mimetypes
import socket
import traceback
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from . import STUDIO_DIR
from .openapi_spec import build_agent_guide, build_openapi_spec
from character_studio.task_engine import build_studio_task
from .project_io import (
    add_fighter_to_project,
    align_fighter_to_vanilla_geometry,
    audit_fighter_vanilla_geometry,
    audit_project,
    batch_calibrate_fighter,
    batch_import_pose_images,
    create_hd_snapshot,
    create_project,
    delete_fighter_portrait_hd,
    delete_pose_hd,
    delete_project,
    export_fighter_references_to_dir,
    export_reference_grids,
    export_yyhpack_bytes,
    generate_alt_color_skin_fighter,
    get_fighter_detail,
    get_hd_review,
    get_portrait_hd_png,
    get_portrait_reference_png,
    get_pose_hd_png,
    get_pose_reference_png,
    get_project_detail,
    get_project_diff,
    get_reference_silhouette_png,
    get_stage_plane_png,
    get_studio_catalog,
    import_existing_hd_pack,
    import_fighter_portrait_hd,
    import_pose_hd_image,
    import_pose_sprite_sheet,
    import_stage_plane,
    install_project_to_launcher,
    launch_hd_playtest,
    list_hd_snapshots,
    list_projects,
    process_pose_image,
    process_stage_plane,
    remove_fighter_from_project,
    render_fighter_contact_sheet,
    render_stage_guide_png,
    restore_hd_snapshot,
    update_hd_review,
    update_pose_calibration,
    update_project_meta,
)

WEB_DIR = STUDIO_DIR / "web"


def _decode_image_payload(body: dict[str, Any]) -> bytes:
    if body.get("png_b64"):
        raw_b64 = str(body["png_b64"]).split(",")[-1]
        return base64.b64decode(raw_b64)
    if body.get("file_path"):
        fp = Path(str(body["file_path"]))
        if not fp.is_file():
            raise FileNotFoundError(f"找不到图片文件: {fp}")
        return fp.read_bytes()
    raise ValueError("请提供 `png_b64` 或本地 `file_path`")


class _ExclusiveThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self) -> None:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class HDStudioHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        pass

    def _base_url(self) -> str:
        host = self.headers.get("Host")
        if host:
            return f"http://{host}"
        addr, port = self.server.server_address[:2]
        return f"http://{addr}:{port}"

    def _send_cors(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Access-Control-Expose-Headers", "X-MD-W, X-MD-H, X-DRAW-W, X-DRAW-H, X-OFF-X, X-OFF-Y")
        self.send_header("Cache-Control", "no-store")

    def _send_json(self, data: Any, status: int = 200) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self._send_cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _send_bytes(self, data: bytes, ctype: str, *, filename: str | None = None, status: int = 200) -> None:
        self.send_response(status)
        self._send_cors()
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(data)

    def _read_json_body(self) -> dict[str, Any]:
        clen = int(self.headers.get("Content-Length") or "0")
        if clen <= 0:
            return {}
        if clen > 256 * 1024 * 1024:
            raise ValueError("请求体超过 256MB 限制")
        raw = self.rfile.read(clen)
        if not raw.strip():
            return {}
        val = json.loads(raw.decode("utf-8"))
        return val if isinstance(val, dict) else {}

    def _serve_static(self, rel_path: str) -> None:
        clean = "index.html" if rel_path in ("", "/") else rel_path.lstrip("/")
        target = (WEB_DIR / clean).resolve()
        try:
            target.relative_to(WEB_DIR.resolve())
        except ValueError:
            self._send_json({"ok": False, "error": "Forbidden"}, 403)
            return
        if not target.is_file():
            self._send_json({"ok": False, "error": f"Not found: {clean}"}, 404)
            return
        ctype, _ = mimetypes.guess_type(str(target))
        if target.suffix == ".js":
            ctype = "application/javascript; charset=utf-8"
        elif target.suffix == ".css":
            ctype = "text/css; charset=utf-8"
        elif target.suffix == ".html":
            ctype = "text/html; charset=utf-8"
        self._send_bytes(target.read_bytes(), ctype or "application/octet-stream")

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self._send_cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def do_PATCH(self) -> None:
        self._dispatch("PATCH")

    def do_PUT(self) -> None:
        self._dispatch("PUT")

    def do_DELETE(self) -> None:
        self._dispatch("DELETE")

    def _dispatch(self, method: str) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if not path.startswith("/api/"):
            if method == "GET":
                self._serve_static(path)
            else:
                self._send_json({"ok": False, "error": "Method not allowed"}, 405)
            return

        segs = [unquote(s) for s in path.strip("/").split("/") if s]
        # Expect /api/v1/...
        if len(segs) < 3 or segs[0] != "api" or segs[1] != "v1":
            self._send_json({"ok": False, "error": f"Unknown API path: {path}"}, 404)
            return
        rest = segs[2:]

        try:
            # --- Discovery ---
            if rest == ["agent-guide"] and method == "GET":
                self._send_json(build_agent_guide(self._base_url()))
                return
            if rest == ["openapi.json"] and method == "GET":
                self._send_json(build_openapi_spec(self._base_url()))
                return
            if rest == ["catalog"] and method == "GET":
                self._send_json({"ok": True, **get_studio_catalog()})
                return
            if rest == ["task", "build"] and method == "POST":
                body = self._read_json_body()
                req = dict(body)
                req.setdefault("studio", "hd")
                req.setdefault("route", "hd_skin")
                req.setdefault("studio_url", self._base_url())
                proj_in = dict(req.get("project") or {})
                pid_in = str(proj_in.get("id") or req.get("project_id") or "").strip()
                if pid_in and not proj_in.get("revision"):
                    try:
                        det = get_project_detail(pid_in)
                        meta = det.get("meta") or {}
                        proj_in["id"] = pid_in
                        proj_in.setdefault("name", meta.get("name_zh") or meta.get("name_en") or pid_in)
                        proj_in["revision"] = det.get("revision", "")
                    except Exception:
                        pass
                req["project"] = proj_in
                self._send_json(build_studio_task(req))
                return
            if len(rest) == 2 and rest[0] == "ref-silhouette" and method == "GET":
                slug = rest[1][:-4] if rest[1].endswith(".png") else rest[1]
                png, metrics = get_reference_silhouette_png(slug)
                self.send_response(200)
                self._send_cors()
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(png)))
                self.send_header("X-MD-W", str(metrics["md_w"]))
                self.send_header("X-MD-H", str(metrics["md_h"]))
                self.send_header("X-DRAW-W", str(metrics["draw_w"]))
                self.send_header("X-DRAW-H", str(metrics["draw_h"]))
                self.send_header("X-OFF-X", str(metrics["off_x"]))
                self.send_header("X-OFF-Y", str(metrics["off_y"]))
                self.end_headers()
                self.wfile.write(png)
                return

            # --- Projects collection ---
            if rest == ["projects"]:
                if method == "GET":
                    self._send_json({"ok": True, "projects": list_projects()})
                    return
                if method == "POST":
                    body = self._read_json_body()
                    det = create_project(
                        body.get("id") or body.get("name_en") or body.get("name_zh") or "my_hd_pack",
                        name_zh=str(body.get("name_zh") or ""),
                        name_en=str(body.get("name_en") or ""),
                        author=str(body.get("author") or "Community"),
                        version=str(body.get("version") or "1.0.0"),
                        priority=int(body.get("priority", 100)),
                        description_zh=str(body.get("description_zh") or ""),
                        description_en=str(body.get("description_en") or ""),
                        init_vanilla_fighters=body.get("init_vanilla_fighters"),
                        init_custom_fighters=body.get("init_custom_fighters"),
                        overwrite=bool(body.get("overwrite", False)),
                    )
                    self._send_json({"ok": True, **det}, 201)
                    return

            if rest == ["projects", "import-pack"] and method == "POST":
                body = self._read_json_body()
                zbytes = base64.b64decode(str(body["zip_b64"]).split(",")[-1]) if body.get("zip_b64") else None
                det = import_existing_hd_pack(
                    source_pack_id=str(body.get("source_pack_id") or ""),
                    zip_path=body.get("file_path") or None,
                    zip_bytes=zbytes,
                    new_project_id=str(body.get("new_project_id") or ""),
                    overwrite=bool(body.get("overwrite", False)),
                )
                self._send_json({"ok": True, **det}, 201)
                return

            # --- Project-scoped routes: /api/v1/projects/{pid}/... ---
            if len(rest) >= 2 and rest[0] == "projects":
                pid = rest[1]
                sub = rest[2:]

                if sub == []:
                    if method == "GET":
                        self._send_json({"ok": True, **get_project_detail(pid)})
                        return
                    if method == "DELETE":
                        ok = delete_project(pid)
                        self._send_json({"ok": ok, "deleted": pid})
                        return

                if sub == ["meta"] and method in ("PATCH", "PUT"):
                    meta = update_project_meta(pid, self._read_json_body())
                    self._send_json({"ok": True, "meta": meta})
                    return

                if sub == ["audit"] and method == "GET":
                    max_err = float((qs.get("max_px_err") or ["4.0"])[0])
                    tmode = str((qs.get("target_mode") or ["auto"])[0])
                    self._send_json(audit_project(pid, geometry_max_px_err=max_err, target_mode=tmode))
                    return

                if sub == ["snapshots"]:
                    if method == "GET":
                        self._send_json({"ok": True, "snapshots": list_hd_snapshots(pid)})
                        return
                    if method == "POST":
                        body = self._read_json_body()
                        snap = create_hd_snapshot(pid, label=str(body.get("label") or ""), source=str(body.get("source") or "manual"))
                        self._send_json({"ok": True, "snapshot": snap, "snapshots": list_hd_snapshots(pid)})
                        return

                if len(sub) == 3 and sub[0] == "snapshots" and sub[2] == "restore" and method == "POST":
                    self._send_json(restore_hd_snapshot(pid, sub[1]))
                    return

                if sub == ["review"]:
                    if method == "GET":
                        self._send_json({"ok": True, "review": get_hd_review(pid)})
                        return
                    if method in ("POST", "PATCH"):
                        self._send_json({"ok": True, "review": update_hd_review(pid, self._read_json_body())})
                        return

                if sub == ["diff"] and method == "GET":
                    self._send_json({"ok": True, **get_project_diff(pid)})
                    return

                if sub == ["export"]:
                    if method == "GET":
                        mode = (qs.get("mode", ["full"])[0] or "full").lower()
                        raw, rep = export_yyhpack_bytes(pid, mode=mode)
                        fname = f"{rep['pack_id']}.yyhpack"
                        self._send_bytes(raw, "application/zip", filename=fname)
                        return
                    if method == "POST":
                        body = self._read_json_body()
                        mode = str(body.get("mode") or "full").lower()
                        raw, rep = export_yyhpack_bytes(pid, mode=mode)
                        out_p = body.get("out_path")
                        if out_p:
                            op = Path(str(out_p))
                            op.parent.mkdir(parents=True, exist_ok=True)
                            op.write_bytes(raw)
                            rep["saved_path"] = str(op.resolve())
                        meta_p = get_project_detail(pid)["meta"]
                        rep["feed_entry"] = {
                            "id": rep["pack_id"],
                            "name": meta_p.get("name_zh") or meta_p.get("name_en") or rep["pack_id"],
                            "type": "hd_pack",
                            "version": meta_p.get("version", "1.0.0"),
                            "author": meta_p.get("author", "Community"),
                            "summary": meta_p.get("description_zh") or meta_p.get("description_en") or "",
                            "download_url": f"https://example.com/releases/{rep['pack_id']}.yyhpack",
                            "sha256": rep["sha256"],
                            "size_bytes": rep["archive_bytes"],
                        }
                        self._send_json(rep)
                        return

                if sub == ["install"] and method == "POST":
                    body = self._read_json_body()
                    rep = install_project_to_launcher(
                        pid,
                        mode=str(body.get("mode") or "full").lower(),
                        enable=bool(body.get("enable", True)),
                    )
                    self._send_json(rep)
                    return

                if sub == ["playtest"] and method == "POST":
                    body = self._read_json_body()
                    rep = launch_hd_playtest(
                        pid,
                        fighter_key=str(body.get("fighter_key") or ""),
                        opponent_slug=str(body.get("opponent_slug") or ""),
                        stage_id=int(body.get("stage_id", 0)),
                        mode=str(body.get("mode") or "full").lower(),
                        inspector=bool(body.get("inspector", True)),
                        stack_launcher_packs=bool(body.get("stack_launcher_packs", True)),
                        action_preset=str(body.get("action_preset") or "idle").lower(),
                        headless_frames=int(body.get("headless_frames", 0)),
                        headless_shot_out=body.get("headless_shot_out") or None,
                    )
                    self._send_json(rep)
                    return

                if sub == ["playtest-shot.png"] and method == "GET":
                    import tempfile as _tf
                    from .project_io import sanitize_id as _sid
                    sp = Path(_tf.gettempdir()) / f"yyh_hd_studio_playtest_{_sid(pid)}" / "hd_preview.png"
                    if not sp.is_file():
                        self._send_json({"ok": False, "error": "No playtest screenshot yet"}, 404)
                        return
                    self._send_bytes(sp.read_bytes(), "image/png")
                    return

                # --- Fighters ---
                if sub == ["fighters", "add"] and method == "POST":
                    body = self._read_json_body()
                    det = add_fighter_to_project(
                        pid,
                        str(body.get("target_id") or ""),
                        kind=str(body.get("kind") or "vanilla"),
                        color_slot=int(body.get("color_slot", 0)),
                        source_path=body.get("source_path") or None,
                        include_duplicate_hashes=bool(body.get("include_duplicate_hashes", False)),
                    )
                    self._send_json({"ok": True, "fighter": det}, 201)
                    return

                if len(sub) >= 2 and sub[0] == "fighters":
                    fkey = sub[1]
                    fsub = sub[2:]

                    if fsub == []:
                        if method == "GET":
                            self._send_json({"ok": True, "fighter": get_fighter_detail(pid, fkey)})
                            return
                        if method == "DELETE":
                            ok = remove_fighter_from_project(pid, fkey)
                            self._send_json({"ok": ok, "removed": fkey})
                            return

                    if fsub == ["contact-sheet.png"] and method == "GET":
                        cols = int(qs.get("cols", ["8"])[0])
                        only_mod = qs.get("only_modified", ["0"])[0] in ("1", "true", "yes")
                        png = render_fighter_contact_sheet(pid, fkey, cols=cols, only_modified=only_mod)
                        self._send_bytes(png, "image/png")
                        return

                    if fsub == ["portrait-ref.png"] and method == "GET":
                        sc = int(qs.get("scale", ["8"])[0])
                        self._send_bytes(get_portrait_reference_png(pid, fkey, scale=sc), "image/png")
                        return

                    if fsub == ["portrait.png"] and method == "GET":
                        png = get_portrait_hd_png(pid, fkey)
                        if png is None:
                            self._send_json({"ok": False, "error": "Portrait HD not uploaded"}, 404)
                            return
                        self._send_bytes(png, "image/png")
                        return

                    if fsub == ["portrait"]:
                        if method in ("POST", "PUT"):
                            body = self._read_json_body()
                            raw = _decode_image_payload(body)
                            rep = import_fighter_portrait_hd(
                                pid, fkey, raw,
                                size=int(body.get("size", 256)),
                                strip_bg=str(body.get("strip_bg") or "none"),
                                defringe=bool(body.get("defringe", False)),
                            )
                            self._send_json(rep)
                            return
                        if method == "DELETE":
                            reset_b = qs.get("reset", ["0"])[0] in ("1", "true", "yes")
                            self._send_json(delete_fighter_portrait_hd(pid, fkey, reset_to_base=reset_b))
                            return

                    if fsub == ["export-refs"] and method == "POST":
                        body = self._read_json_body()
                        out_dir = body.get("out_dir")
                        if not out_dir:
                            raise ValueError("需要指定 `out_dir` 导出目录")
                        rep = export_fighter_references_to_dir(pid, fkey, out_dir, scale=int(body.get("scale", 4)))
                        self._send_json(rep)
                        return

                    if fsub == ["export-ref-grids.zip"] and method == "GET":
                        cols = int(qs.get("cols", ["4"])[0])
                        rows = int(qs.get("rows", ["4"])[0])
                        csz = int(qs.get("cell_size", ["256"])[0])
                        inc_lbl = qs.get("labels", ["1"])[0] not in ("0", "false", "no")
                        zbytes, _ = export_reference_grids(
                            pid, fkey, cols=cols, rows=rows, cell_size=csz,
                            include_labels=inc_lbl, return_zip=True,
                        )
                        fname = f"{fkey.replace(':', '_')}_ref_grids.zip"
                        self._send_bytes(zbytes, "application/zip", filename=fname)
                        return

                    if fsub == ["export-ref-grids"] and method == "POST":
                        body = self._read_json_body()
                        rep = export_reference_grids(
                            pid, fkey,
                            cols=int(body.get("cols", 4)),
                            rows=int(body.get("rows", 4)),
                            cell_size=int(body.get("cell_size", 256)),
                            out_dir=body.get("out_dir") or None,
                            include_labels=bool(body.get("include_labels", True)),
                            return_zip=False,
                        )
                        self._send_json(rep)
                        return

                    if fsub == ["generate-alt-skin"] and method == "POST":
                        body = self._read_json_body()
                        rep = generate_alt_color_skin_fighter(
                            pid, fkey,
                            target_color_slot=int(body.get("target_color_slot", 1)),
                            preset=str(body.get("preset") or "kof_blue"),
                            hue_shift=float(body["hue_shift"]) if body.get("hue_shift") is not None else None,
                            sat_scale=float(body["sat_scale"]) if body.get("sat_scale") is not None else None,
                            val_scale=float(body["val_scale"]) if body.get("val_scale") is not None else None,
                            protect_skin=bool(body["protect_skin"]) if body.get("protect_skin") is not None else None,
                            protect_hair_gold=bool(body["protect_hair_gold"]) if body.get("protect_hair_gold") is not None else None,
                        )
                        self._send_json(rep)
                        return

                    if fsub == ["geometry-audit"] and method == "GET":
                        max_err = float((qs.get("max_px_err") or ["4.0"])[0])
                        tmode = str((qs.get("target_mode") or ["fighter_frames"])[0])
                        self._send_json(audit_fighter_vanilla_geometry(pid, fkey, max_px_err=max_err, target_mode=tmode))
                        return

                    if fsub == ["align-vanilla-geometry"] and method == "POST":
                        body = self._read_json_body()
                        rep = align_fighter_to_vanilla_geometry(
                            pid,
                            fkey,
                            pose_ids=body.get("pose_ids"),
                            height_scale=float(body.get("height_scale", 1.0)),
                            foot_y_bias=float(body.get("foot_y_bias", 0.0)),
                            preserve_detached_fx_body=bool(body.get("preserve_detached_fx_body", True)),
                        )
                        self._send_json(rep)
                        return

                    if fsub == ["batch-calibrate"] and method == "POST":
                        body = self._read_json_body()
                        rep = batch_calibrate_fighter(
                            pid, fkey,
                            pose_ids=body.get("pose_ids"),
                            op=str(body.get("op") or "auto_calibrate"),
                            params=body.get("params") or {},
                        )
                        self._send_json(rep)
                        return

                    if fsub == ["poses", "batch-import"] and method == "POST":
                        body = self._read_json_body()
                        rep = batch_import_pose_images(
                            pid, fkey,
                            items=body.get("items"),
                            directory=body.get("directory") or None,
                            strip_bg=str(body.get("strip_bg") or "none"),
                            defringe=bool(body.get("defringe", True)),
                            auto_calibrate=bool(body.get("auto_calibrate", True)),
                            height_scale=float(body.get("height_scale", 1.0)),
                        )
                        self._send_json(rep)
                        return

                    if fsub == ["poses", "import-sheet"] and method == "POST":
                        body = self._read_json_body()
                        raw = _decode_image_payload(body)
                        si = int(body["sheet_index"]) if body.get("sheet_index") is not None else None
                        rep = import_pose_sprite_sheet(
                            pid, fkey, raw,
                            cols=int(body.get("cols", 4)),
                            rows=int(body.get("rows", 4)),
                            pose_ids=list(body.get("pose_ids") or []),
                            sheet_index=si,
                            strip_bg=str(body.get("strip_bg") or "auto"),
                            defringe=bool(body.get("defringe", True)),
                            auto_calibrate=bool(body.get("auto_calibrate", True)),
                            edge_inset=int(body.get("edge_inset", 6)),
                            use_ref_key=bool(body.get("use_ref_key", True)),
                            height_scale=float(body.get("height_scale", 1.0)),
                        )
                        self._send_json(rep)
                        return

                    if len(fsub) >= 2 and fsub[0] == "poses":
                        pose_id = fsub[1]
                        psub = fsub[2:]

                        if psub == [] and method in ("PATCH", "PUT"):
                            pentry = update_pose_calibration(pid, fkey, pose_id, self._read_json_body())
                            self._send_json({"ok": True, "pose": pentry})
                            return

                        if psub == ["ref.png"] and method == "GET":
                            sc = int(qs.get("scale", ["4"])[0])
                            self._send_bytes(get_pose_reference_png(pid, fkey, pose_id, scale=sc), "image/png")
                            return

                        if psub == ["hd.png"] and method == "GET":
                            png = get_pose_hd_png(pid, fkey, pose_id)
                            if png is None:
                                self._send_json({"ok": False, "error": "Pose HD not uploaded"}, 404)
                                return
                            self._send_bytes(png, "image/png")
                            return

                        if psub == ["hd"]:
                            if method in ("POST", "PUT"):
                                body = self._read_json_body()
                                raw = _decode_image_payload(body)
                                pentry = import_pose_hd_image(
                                    pid, fkey, pose_id, raw,
                                    strip_bg=str(body.get("strip_bg") or "none"),
                                    defringe=bool(body.get("defringe", True)),
                                    auto_calibrate=bool(body.get("auto_calibrate", True)),
                                    height_scale=float(body.get("height_scale", 1.0)),
                                    foot_y_bias=float(body.get("foot_y_bias", 0.0)),
                                    keep_existing_calib=bool(body.get("keep_existing_calib", False)),
                                    edge_inset=int(body.get("edge_inset", 0)),
                                    use_ref_key=bool(body.get("use_ref_key", True)),
                                )
                                self._send_json({"ok": True, "pose": pentry})
                                return
                            if method == "DELETE":
                                pentry = delete_pose_hd(pid, fkey, pose_id)
                                self._send_json({"ok": True, "pose": pentry})
                                return

                        if psub == ["process"] and method == "POST":
                            body = self._read_json_body()
                            pentry = process_pose_image(
                                pid, fkey, pose_id,
                                op=str(body.get("op") or "defringe"),
                                params=body.get("params") or {},
                            )
                            self._send_json({"ok": True, "pose": pentry})
                            return

                # --- Stages ---
                if len(sub) >= 3 and sub[0] == "stages":
                    sid = int(sub[1])
                    st_act = sub[2]

                    if st_act == "guide.png" and method == "GET":
                        self._send_bytes(render_stage_guide_png(sid), "image/png")
                        return

                    if st_act in ("plane_a.png", "plane_b.png") and method == "GET":
                        plane = st_act[:-4]
                        png = get_stage_plane_png(pid, sid, plane)
                        if png is None:
                            self._send_json({"ok": False, "error": f"Stage {sid:02d} {plane} not uploaded"}, 404)
                            return
                        self._send_bytes(png, "image/png")
                        return

                    if st_act in ("plane_a", "plane_b"):
                        if len(sub) == 3 and method in ("POST", "PUT"):
                            body = self._read_json_body()
                            raw = _decode_image_payload(body)
                            rep = import_stage_plane(
                                pid, sid, st_act, raw,
                                auto_resize=bool(body.get("auto_resize", True)),
                                make_seamless=bool(body.get("make_seamless", False)),
                                strip_white=bool(body.get("strip_white", False)),
                                grade_gamma=float(body.get("grade_gamma", 1.0)),
                            )
                            self._send_json(rep)
                            return
                        if len(sub) == 4 and sub[3] == "process" and method == "POST":
                            body = self._read_json_body()
                            rep = process_stage_plane(
                                pid, sid, st_act,
                                op=str(body.get("op") or "seamless"),
                                params=body.get("params") or {},
                            )
                            self._send_json(rep)
                            return

            self._send_json({"ok": False, "error": f"Endpoint not found: {method} {path}"}, 404)

        except FileNotFoundError as exc:
            self._send_json({"ok": False, "error": str(exc)}, 404)
        except KeyError as exc:
            self._send_json({"ok": False, "error": str(exc)}, 404)
        except ValueError as exc:
            self._send_json({"ok": False, "error": str(exc)}, 400)
        except Exception as exc:
            self._send_json({"ok": False, "error": str(exc), "trace": traceback.format_exc()[-1200:]}, 500)


def start_server(host: str = "127.0.0.1", port: int = 19960, max_probe: int = 20) -> ThreadingHTTPServer:
    """Start HD Studio HTTP server on `port` (auto-probing subsequent ports on collision)."""
    last_err: OSError | None = None
    for p in range(port, port + max_probe):
        try:
            return _ExclusiveThreadingHTTPServer((host, p), HDStudioHandler)
        except OSError as exc:
            last_err = exc
            continue
    raise RuntimeError(f"无法绑定端口 {port}..{port + max_probe - 1}: {last_err}")
