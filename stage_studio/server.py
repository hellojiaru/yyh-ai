# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
"""Zero-Dependency Local HTTP & Agent-First REST API Server for YYH Stage Studio (port 19970)."""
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
from urllib.parse import unquote, urlparse

from . import DEFAULT_PORT, STAGE_MODS_DIR, STUDIO_DIR, __version__
from .openapi_spec import build_agent_guide, build_openapi_spec
from character_studio.storage_core import RevisionConflictError
from character_studio.task_engine import build_studio_task
from .project_io import (
    audit_project,
    create_project,
    create_stage_snapshot,
    delete_bgm_wav,
    delete_project,
    delete_stage_layer,
    export_yyhstage_bytes,
    generate_bgm_into_project,
    generate_feed_entry,
    generate_theme_into_project,
    get_bgm_wav_bytes,
    get_layer_png_bytes,
    get_playtest_status,
    get_project_detail,
    get_safe_zone_blueprint_png,
    get_stage_mods_dir,
    get_stage_review,
    get_studio_catalog,
    import_bgm_wav,
    import_stage_layer,
    import_yyhstage_bytes,
    install_project_to_launcher,
    launch_stage_playtest,
    verify_stage_gimmicks_isolated,
    list_projects,
    list_stage_snapshots,
    process_stage_layer,
    project_dir,
    restore_stage_snapshot,
    sanitize_id,
    stop_active_playtest,
    update_stage_config,
    update_stage_review,
)

WEB_DIR = STUDIO_DIR / "web"


def _decode_b64_or_path(body: dict[str, Any], b64_keys: tuple[str, ...]) -> bytes:
    for k in b64_keys:
        if body.get(k):
            raw = str(body[k]).split(",")[-1]
            return base64.b64decode(raw)
    if body.get("file_path"):
        fp = Path(str(body["file_path"]))
        if not fp.is_file():
            raise FileNotFoundError(f"找不到文件: {fp}")
        return fp.read_bytes()
    raise ValueError(f"请提供 {' / '.join(b64_keys)} 或本地 file_path")


class _ExclusiveThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self) -> None:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class StageStudioHandler(BaseHTTPRequestHandler):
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
            safe_fn = filename.replace('"', "_")
            self.send_header("Content-Disposition", f'attachment; filename="{safe_fn}"')
        self.end_headers()
        self.wfile.write(data)

    def _read_json(self) -> dict[str, Any]:
        clen = int(self.headers.get("Content-Length") or "0")
        if clen <= 0:
            return {}
        if clen > 140 * 1024 * 1024:
            raise ValueError("请求体超过 140 MB 上限")
        raw = self.rfile.read(clen)
        return json.loads(raw.decode("utf-8")) if raw else {}

    def _handle_exc(self, exc: Exception) -> None:
        if isinstance(exc, RevisionConflictError):
            self._send_json(exc.to_dict(), status=409)
        elif isinstance(exc, FileNotFoundError):
            self._send_json({"ok": False, "error": str(exc)}, status=404)
        elif isinstance(exc, FileExistsError):
            self._send_json({"ok": False, "error": str(exc)}, status=409)
        elif isinstance(exc, (ValueError, KeyError)):
            self._send_json({"ok": False, "error": str(exc)}, status=400)
        else:
            traceback.print_exc()
            self._send_json({"ok": False, "error": str(exc)}, status=500)

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self._send_cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _serve_static(self, path: str) -> None:
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        target = (WEB_DIR / rel).resolve()
        if not str(target).startswith(str(WEB_DIR.resolve())) or not target.is_file():
            self._send_json({"ok": False, "error": f"Not found: {path}"}, status=404)
            return
        ctype, _ = mimetypes.guess_type(str(target))
        if target.suffix == ".js":
            ctype = "application/javascript; charset=utf-8"
        elif target.suffix == ".css":
            ctype = "text/css; charset=utf-8"
        elif target.suffix == ".html":
            ctype = "text/html; charset=utf-8"
        self._send_bytes(target.read_bytes(), ctype or "application/octet-stream")

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        try:
            if not path.startswith("/api/"):
                self._serve_static(path)
                return

            if path == "/api/v1/health":
                self._send_json({"ok": True, "studio": "YYH Stage Studio", "version": __version__})
                return
            if path == "/api/v1/playtest/status":
                self._send_json(get_playtest_status())
                return
            if path == "/api/v1/agent-guide":
                self._send_json(build_agent_guide(self._base_url()))
                return
            if path == "/api/v1/openapi.json":
                self._send_json(build_openapi_spec(self._base_url()))
                return
            if path == "/api/v1/catalog":
                self._send_json(get_studio_catalog())
                return
            if path == "/api/v1/blueprint.png":
                self._send_bytes(get_safe_zone_blueprint_png(), "image/png", filename="yyh_stage_blueprint_2048x1024.png")
                return
            if path == "/api/v1/task/build":
                req = dict(body)
                req.setdefault("studio", "stage")
                req.setdefault("studio_url", self._base_url())
                proj_in = dict(req.get("project") or {})
                pid_in = str(proj_in.get("id") or req.get("project_id") or "").strip()
                if pid_in and not proj_in.get("revision"):
                    try:
                        det = get_project_detail(pid_in)
                        cfg_d = det.get("config") or {}
                        proj_in["id"] = pid_in
                        proj_in.setdefault("name", cfg_d.get("name", pid_in))
                        proj_in["revision"] = det.get("revision", "")
                        proj_in.setdefault("weather_type", (cfg_d.get("visual") or {}).get("weather_type", "none"))
                        proj_in.setdefault("gimmick_count", len([g for g in (cfg_d.get("gimmicks") or []) if g.get("enabled", True)]))
                        proj_in.setdefault("has_bgm", bool((det.get("bgm") or {}).get("exists")))
                    except Exception:
                        pass
                req["project"] = proj_in
                self._send_json(build_studio_task(req))
                return

            if path == "/api/v1/playtest/stop":
                self._send_json(stop_active_playtest())
                return

            if path == "/api/v1/projects":
                self._send_json({"ok": True, "projects": list_projects()})
                return

            parts = [p for p in path.split("/") if p]
            # /api/v1/projects/{pid}[/...]
            if len(parts) >= 4 and parts[:3] == ["api", "v1", "projects"]:
                pid = parts[3]
                if len(parts) == 4:
                    self._send_json(get_project_detail(pid))
                    return
                sub = parts[4]
                if sub == "audit" and len(parts) == 5:
                    self._send_json(audit_project(pid))
                    return
                if sub == "snapshots" and len(parts) == 5:
                    self._send_json({"ok": True, "snapshots": list_stage_snapshots(pid)})
                    return
                if sub == "review" and len(parts) == 5:
                    self._send_json({"ok": True, "review": get_stage_review(pid)})
                    return
                if sub == "export" and len(parts) == 5:
                    raw, rep = export_yyhstage_bytes(pid)
                    self._send_bytes(raw, "application/zip", filename=rep["filename"])
                    return
                if sub == "bgm" and len(parts) == 5:
                    self._send_bytes(get_bgm_wav_bytes(pid), "audio/wav")
                    return
                if sub == "playtest-shot.png" and len(parts) == 5:
                    sp = project_dir(pid) / "playtest_shot.png"
                    if not sp.is_file():
                        raise FileNotFoundError("尚未生成无头实机预览截图")
                    self._send_bytes(sp.read_bytes(), "image/png")
                    return
                if sub == "layers" and len(parts) == 6:
                    self._send_bytes(get_layer_png_bytes(pid, parts[5]), "image/png")
                    return

            self._send_json({"ok": False, "error": f"Unknown GET endpoint: {path}"}, status=404)
        except Exception as exc:
            self._handle_exc(exc)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        try:
            body = self._read_json()

            if path == "/api/v1/task/build":
                req = dict(body)
                req.setdefault("studio", "stage")
                req.setdefault("studio_url", self._base_url())
                proj_in = dict(req.get("project") or {})
                pid_in = str(proj_in.get("id") or req.get("project_id") or "").strip()
                if pid_in and not proj_in.get("revision"):
                    try:
                        det = get_project_detail(pid_in)
                        cfg_d = det.get("config") or {}
                        proj_in["id"] = pid_in
                        proj_in.setdefault("name", cfg_d.get("name", pid_in))
                        proj_in["revision"] = det.get("revision", "")
                        proj_in.setdefault("weather_type", (cfg_d.get("visual") or {}).get("weather_type", "none"))
                        proj_in.setdefault("gimmick_count", len([g for g in (cfg_d.get("gimmicks") or []) if g.get("enabled", True)]))
                        proj_in.setdefault("has_bgm", bool((det.get("bgm") or {}).get("exists")))
                    except Exception:
                        pass
                req["project"] = proj_in
                self._send_json(build_studio_task(req))
                return

            if path == "/api/v1/playtest/stop":
                self._send_json(stop_active_playtest())
                return

            if path == "/api/v1/projects":
                pid = sanitize_id(body.get("id") or body.get("project_id") or body.get("name_zh") or "custom_stage")
                res = create_project(
                    pid,
                    name_zh=str(body.get("name_zh") or body.get("name") or ""),
                    name_en=str(body.get("name_en") or ""),
                    author=str(body.get("author") or "Community"),
                    theme_id=str(body.get("theme_id") or body.get("theme") or "volcanic_caldera"),
                    generate_art=bool(body.get("generate_art", True)),
                    overwrite=bool(body.get("overwrite", False)),
                )
                self._send_json(res, status=201)
                return

            if path == "/api/v1/projects/import":
                src_mod_id = str(body.get("source_mod_id") or "").strip()
                if src_mod_id:
                    cand = get_stage_mods_dir() / (src_mod_id if src_mod_id.endswith(".yyhstage") else f"{src_mod_id}.yyhstage")
                    if not cand.is_file():
                        raise FileNotFoundError(f"找不到已安装地图模组: {cand}")
                    raw_b = cand.read_bytes()
                else:
                    raw_b = _decode_b64_or_path(body, ("archive_b64", "zip_b64", "file_b64"))
                res = import_yyhstage_bytes(
                    raw_b,
                    new_project_id=body.get("new_project_id"),
                    overwrite=bool(body.get("overwrite", False)),
                )
                self._send_json(res, status=201)
                return

            parts = [p for p in path.split("/") if p]
            if len(parts) >= 5 and parts[:3] == ["api", "v1", "projects"]:
                pid = parts[3]
                sub = parts[4]

                if sub == "generate-theme" and len(parts) == 5:
                    res = generate_theme_into_project(
                        pid,
                        str(body.get("theme_id") or "volcanic_caldera"),
                        apply_visual=bool(body.get("apply_visual", True)),
                        apply_rules_and_gimmicks=bool(body.get("apply_rules_and_gimmicks", True)),
                    )
                    self._send_json(res)
                    return

                if sub == "layers" and len(parts) == 6:
                    layer = parts[5]
                    raw_b = _decode_b64_or_path(body, ("png_b64", "image_b64"))
                    res = import_stage_layer(
                        pid,
                        layer,
                        raw_b,
                        auto_resize=bool(body.get("auto_resize", True)),
                        make_seamless=bool(body.get("make_seamless", False)),
                        strip_sky=str(body.get("strip_sky") or "none"),
                    )
                    self._send_json(res)
                    return

                if sub == "layers" and len(parts) == 7 and parts[6] == "process":
                    layer = parts[5]
                    tint_in = body.get("tint")
                    tint = (1.0, 1.0, 1.0)
                    if isinstance(tint_in, (list, tuple)) and len(tint_in) >= 3:
                        tint = (float(tint_in[0]), float(tint_in[1]), float(tint_in[2]))
                    res = process_stage_layer(
                        pid,
                        layer,
                        str(body.get("op") or "seamless"),
                        blend_px=int(body.get("blend_px", 96)),
                        sky_mode=str(body.get("sky_mode") or "auto"),
                        tolerance=int(body.get("tolerance", 38)),
                        brightness=float(body.get("brightness", 1.0)),
                        contrast=float(body.get("contrast", 1.0)),
                        saturation=float(body.get("saturation", 1.0)),
                        tint=tint,
                    )
                    self._send_json(res)
                    return

                if sub == "bgm" and len(parts) == 5:
                    raw_b = _decode_b64_or_path(body, ("wav_b64", "audio_b64"))
                    res = import_bgm_wav(
                        pid,
                        raw_b,
                        filename=str(body.get("filename") or "bgm.wav"),
                        bgm_mode=str(body.get("bgm_mode") or "mix"),
                    )
                    self._send_json(res)
                    return

                if sub == "bgm" and len(parts) == 6 and parts[5] == "generate":
                    res = generate_bgm_into_project(
                        pid,
                        theme_id=body.get("theme_id"),
                        duration_sec=float(body.get("duration_sec", 8.0)),
                    )
                    self._send_json(res)
                    return

                if sub == "playtest" and len(parts) == 5:
                    res = launch_stage_playtest(
                        pid,
                        p1_slug=str(body.get("p1_slug") or "yusuke"),
                        p2_slug=str(body.get("p2_slug") or "toguro"),
                        inspector=bool(body.get("inspector", True)),
                        stack_hd_packs=bool(body.get("stack_hd_packs", True)),
                        headless=bool(body.get("headless", False)),
                        headless_frames=int(body.get("headless_frames", 365)),
                        headless_shot_out=body.get("headless_shot_out"),
                    )
                    self._send_json(res)
                    return

                if sub in ("verify-gimmicks", "verify_gimmicks") and len(parts) == 5:
                    res = verify_stage_gimmicks_isolated(
                        pid,
                        p1_slug=str(body.get("p1_slug") or "yusuke"),
                        p2_slug=str(body.get("p2_slug") or "toguro"),
                        headless_frames=int(body.get("headless_frames", 365)),
                    )
                    self._send_json(res)
                    return

                if sub == "install" and len(parts) == 5:
                    res = install_project_to_launcher(
                        pid,
                        enable=bool(body.get("enable", True)),
                        select_in_launcher=bool(body.get("select_in_launcher", False)),
                    )
                    self._send_json(res)
                    return

                if sub == "feed" and len(parts) == 5:
                    res = generate_feed_entry(pid, download_url=str(body.get("download_url") or ""))
                    self._send_json(res)
                    return

                if sub == "snapshots" and len(parts) == 5:
                    snap = create_stage_snapshot(
                        pid,
                        label=str(body.get("label") or ""),
                        source=str(body.get("source") or "manual"),
                    )
                    self._send_json({"ok": True, "snapshot": snap, "snapshots": list_stage_snapshots(pid)})
                    return

                if sub == "snapshots" and len(parts) == 7 and parts[6] == "restore":
                    res = restore_stage_snapshot(pid, parts[5])
                    self._send_json(res)
                    return

                if sub == "review" and len(parts) == 5:
                    rev = update_stage_review(pid, body)
                    self._send_json({"ok": True, "review": rev})
                    return

            self._send_json({"ok": False, "error": f"Unknown POST endpoint: {path}"}, status=404)
        except Exception as exc:
            self._handle_exc(exc)

    def do_PATCH(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        try:
            body = self._read_json()
            parts = [p for p in path.split("/") if p]
            if len(parts) == 4 and parts[:3] == ["api", "v1", "projects"]:
                self._send_json(update_stage_config(parts[3], body))
                return
            self._send_json({"ok": False, "error": f"Unknown PATCH endpoint: {path}"}, status=404)
        except Exception as exc:
            self._handle_exc(exc)

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        try:
            parts = [p for p in path.split("/") if p]
            if len(parts) == 4 and parts[:3] == ["api", "v1", "projects"]:
                self._send_json(delete_project(parts[3]))
                return
            if len(parts) == 5 and parts[:3] == ["api", "v1", "projects"] and parts[4] == "bgm":
                self._send_json(delete_bgm_wav(parts[3]))
                return
            if len(parts) == 6 and parts[:3] == ["api", "v1", "projects"] and parts[4] == "layers":
                self._send_json(delete_stage_layer(parts[3], parts[5]))
                return
            self._send_json({"ok": False, "error": f"Unknown DELETE endpoint: {path}"}, status=404)
        except Exception as exc:
            self._handle_exc(exc)


def start_server(host: str = "127.0.0.1", port: int = DEFAULT_PORT) -> ThreadingHTTPServer:
    for cand in range(port, port + 10):
        try:
            return _ExclusiveThreadingHTTPServer((host, cand), StageStudioHandler)
        except OSError:
            continue
    return _ExclusiveThreadingHTTPServer((host, 0), StageStudioHandler)
