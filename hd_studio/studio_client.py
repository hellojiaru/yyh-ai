"""Zero-Dependency Python SDK for YYH HD Pack Studio (`/api/v1`).

Usage:
    from hd_studio.studio_client import HDStudioClient
    api = HDStudioClient("http://127.0.0.1:19960")
    api.import_pack(source_pack_id="yyh_hd_complete_v2", new_project_id="my_remix")
"""
from __future__ import annotations

import base64
import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


class HDStudioClient:
    def __init__(self, base_url: str = "http://127.0.0.1:19960", timeout: int = 120) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = int(timeout)

    def _req(self, method: str, path: str, body: dict[str, Any] | None = None, *, raw_bytes: bool = False) -> Any:
        url = f"{self.base_url}{path}"
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        headers = {"Accept": "*/*"}
        if data is not None:
            headers["Content-Type"] = "application/json; charset=utf-8"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read()
                if raw_bytes:
                    return raw
                return json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            try:
                err_obj = json.loads(err_body)
                msg = err_obj.get("error") or err_body
            except Exception:
                msg = err_body
            raise RuntimeError(f"HTTP {exc.code} {method} {path}: {msg}") from exc

    # --- Discovery ---
    def agent_guide(self) -> dict[str, Any]:
        return self._req("GET", "/api/v1/agent-guide")

    def openapi(self) -> dict[str, Any]:
        return self._req("GET", "/api/v1/openapi.json")

    def catalog(self) -> dict[str, Any]:
        return self._req("GET", "/api/v1/catalog")

    # --- Projects ---
    def list_projects(self) -> list[dict[str, Any]]:
        return self._req("GET", "/api/v1/projects")["projects"]

    def create_project(
        self,
        pid: str,
        *,
        name_zh: str = "",
        name_en: str = "",
        author: str = "Community",
        version: str = "1.0.0",
        priority: int = 100,
        init_vanilla_fighters: list[str] | None = None,
        init_custom_fighters: list[str] | None = None,
        overwrite: bool = False,
    ) -> dict[str, Any]:
        return self._req("POST", "/api/v1/projects", {
            "id": pid, "name_zh": name_zh, "name_en": name_en, "author": author,
            "version": version, "priority": priority,
            "init_vanilla_fighters": init_vanilla_fighters,
            "init_custom_fighters": init_custom_fighters,
            "overwrite": overwrite,
        })

    def import_pack(
        self,
        *,
        source_pack_id: str = "",
        file_path: str | Path | None = None,
        new_project_id: str = "",
        overwrite: bool = False,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "source_pack_id": source_pack_id,
            "new_project_id": new_project_id,
            "overwrite": overwrite,
        }
        if file_path is not None:
            body["file_path"] = str(Path(file_path).resolve())
        return self._req("POST", "/api/v1/projects/import-pack", body)

    def get_project(self, pid: str) -> dict[str, Any]:
        return self._req("GET", f"/api/v1/projects/{urllib.parse.quote(pid)}")

    def update_meta(self, pid: str, **patch: Any) -> dict[str, Any]:
        return self._req("PATCH", f"/api/v1/projects/{urllib.parse.quote(pid)}/meta", patch)

    def delete_project(self, pid: str) -> dict[str, Any]:
        return self._req("DELETE", f"/api/v1/projects/{urllib.parse.quote(pid)}")

    # --- Fighters & Poses ---
    def add_fighter(
        self,
        pid: str,
        target_id: str,
        *,
        kind: str = "vanilla",
        color_slot: int = 0,
        source_path: str | Path | None = None,
    ) -> dict[str, Any]:
        return self._req("POST", f"/api/v1/projects/{urllib.parse.quote(pid)}/fighters/add", {
            "target_id": target_id, "kind": kind, "color_slot": color_slot,
            "source_path": str(source_path) if source_path else "",
        })

    def get_fighter(self, pid: str, fkey: str) -> dict[str, Any]:
        return self._req("GET", f"/api/v1/projects/{urllib.parse.quote(pid)}/fighters/{urllib.parse.quote(fkey)}")["fighter"]

    def download_pose_ref(self, pid: str, fkey: str, pose_id: str, out_path: str | Path, *, scale: int = 4) -> Path:
        raw = self._req(
            "GET",
            f"/api/v1/projects/{urllib.parse.quote(pid)}/fighters/{urllib.parse.quote(fkey)}/poses/{urllib.parse.quote(pose_id)}/ref.png?scale={int(scale)}",
            raw_bytes=True,
        )
        op = Path(out_path)
        op.parent.mkdir(parents=True, exist_ok=True)
        op.write_bytes(raw)
        return op

    def import_pose_hd(
        self,
        pid: str,
        fkey: str,
        pose_id: str,
        image_path: str | Path,
        *,
        strip_bg: str = "none",
        defringe: bool = True,
        auto_calibrate: bool = True,
        height_scale: float = 1.0,
        foot_y_bias: float = 0.0,
    ) -> dict[str, Any]:
        return self._req(
            "POST",
            f"/api/v1/projects/{urllib.parse.quote(pid)}/fighters/{urllib.parse.quote(fkey)}/poses/{urllib.parse.quote(pose_id)}/hd",
            {
                "file_path": str(Path(image_path).resolve()),
                "strip_bg": strip_bg, "defringe": defringe, "auto_calibrate": auto_calibrate,
                "height_scale": height_scale, "foot_y_bias": foot_y_bias,
            },
        )

    def batch_import_poses(
        self,
        pid: str,
        fkey: str,
        *,
        directory: str | Path | None = None,
        items: list[dict[str, Any]] | None = None,
        strip_bg: str = "none",
        defringe: bool = True,
        auto_calibrate: bool = True,
    ) -> dict[str, Any]:
        return self._req(
            "POST",
            f"/api/v1/projects/{urllib.parse.quote(pid)}/fighters/{urllib.parse.quote(fkey)}/poses/batch-import",
            {
                "directory": str(Path(directory).resolve()) if directory else "",
                "items": items, "strip_bg": strip_bg, "defringe": defringe, "auto_calibrate": auto_calibrate,
            },
        )

    def update_pose(self, pid: str, fkey: str, pose_id: str, **patch: Any) -> dict[str, Any]:
        return self._req(
            "PATCH",
            f"/api/v1/projects/{urllib.parse.quote(pid)}/fighters/{urllib.parse.quote(fkey)}/poses/{urllib.parse.quote(pose_id)}",
            patch,
        )

    def process_pose(self, pid: str, fkey: str, pose_id: str, op: str, **params: Any) -> dict[str, Any]:
        return self._req(
            "POST",
            f"/api/v1/projects/{urllib.parse.quote(pid)}/fighters/{urllib.parse.quote(fkey)}/poses/{urllib.parse.quote(pose_id)}/process",
            {"op": op, "params": params},
        )

    def batch_calibrate(self, pid: str, fkey: str, op: str = "auto_calibrate", pose_ids: list[str] | None = None, **params: Any) -> dict[str, Any]:
        return self._req(
            "POST",
            f"/api/v1/projects/{urllib.parse.quote(pid)}/fighters/{urllib.parse.quote(fkey)}/batch-calibrate",
            {"op": op, "pose_ids": pose_ids, "params": params},
        )

    def export_refs(self, pid: str, fkey: str, out_dir: str | Path, *, scale: int = 4) -> dict[str, Any]:
        return self._req(
            "POST",
            f"/api/v1/projects/{urllib.parse.quote(pid)}/fighters/{urllib.parse.quote(fkey)}/export-refs",
            {"out_dir": str(Path(out_dir).resolve()), "scale": scale},
        )

    def export_ref_grids(
        self,
        pid: str,
        fkey: str,
        out_dir: str | Path,
        *,
        cols: int = 4,
        rows: int = 4,
        cell_size: int = 256,
        include_labels: bool = True,
    ) -> dict[str, Any]:
        """Export numbered `cols x rows` reference grids + `portrait_ref_256.png` + `grids_manifest.json`."""
        return self._req(
            "POST",
            f"/api/v1/projects/{urllib.parse.quote(pid)}/fighters/{urllib.parse.quote(fkey)}/export-ref-grids",
            {
                "out_dir": str(Path(out_dir).resolve()),
                "cols": cols,
                "rows": rows,
                "cell_size": cell_size,
                "include_labels": include_labels,
            },
        )

    def import_sprite_sheet(
        self,
        pid: str,
        fkey: str,
        sheet_path: str | Path,
        *,
        sheet_index: int | None = 0,
        cols: int = 4,
        rows: int = 4,
        pose_ids: list[str] | None = None,
        strip_bg: str = "auto",
        edge_inset: int = 6,
        use_ref_key: bool = True,
        defringe: bool = True,
        auto_calibrate: bool = True,
        height_scale: float = 1.0,
    ) -> dict[str, Any]:
        """Slice & import a `cols x rows` sprite sheet with residual grid-line inset + ref-guided white-clothing-safe keying!"""
        body: dict[str, Any] = {
            "file_path": str(Path(sheet_path).resolve()),
            "cols": cols,
            "rows": rows,
            "strip_bg": strip_bg,
            "edge_inset": edge_inset,
            "use_ref_key": use_ref_key,
            "defringe": defringe,
            "auto_calibrate": auto_calibrate,
            "height_scale": height_scale,
        }
        if pose_ids:
            body["pose_ids"] = list(pose_ids)
        elif sheet_index is not None:
            body["sheet_index"] = int(sheet_index)
        return self._req(
            "POST",
            f"/api/v1/projects/{urllib.parse.quote(pid)}/fighters/{urllib.parse.quote(fkey)}/poses/import-sheet",
            body,
        )

    def batch_transform(
        self,
        pid: str,
        fkey: str,
        *,
        scale_mul: float = 1.0,
        dx: float = 0.0,
        dy: float = 0.0,
        pose_ids: list[str] | None = None,
        keep_center: bool = True,
    ) -> dict[str, Any]:
        """Fast character-wide batch scale & offset adjustment (metadata-only, <10ms across all poses)."""
        return self.batch_calibrate(
            pid, fkey, op="transform", pose_ids=pose_ids,
            scale_mul=scale_mul, dx=dx, dy=dy, keep_center=keep_center,
        )

    def geometry_audit(self, pid: str, fkey: str, *, max_px_err: float = 4.0) -> dict[str, Any]:
        """Audit every HD pose against its native 1994 MD bbox (`md_w`/`md_h`/center/foot) & detect detached FX."""
        return self._req(
            "GET",
            f"/api/v1/projects/{urllib.parse.quote(pid)}/fighters/{urllib.parse.quote(fkey)}/geometry-audit?max_px_err={float(max_px_err)}",
        )

    def align_vanilla_geometry(
        self,
        pid: str,
        fkey: str,
        *,
        pose_ids: list[str] | None = None,
        height_scale: float = 1.0,
        foot_y_bias: float = 0.0,
        preserve_detached_fx_body: bool = True,
    ) -> dict[str, Any]:
        """One-click align all HD poses to native 1994 MD geometry (body-locked even on detached-FX poses!)."""
        body: dict[str, Any] = {
            "height_scale": float(height_scale),
            "foot_y_bias": float(foot_y_bias),
            "preserve_detached_fx_body": bool(preserve_detached_fx_body),
        }
        if pose_ids:
            body["pose_ids"] = list(pose_ids)
        return self._req(
            "POST",
            f"/api/v1/projects/{urllib.parse.quote(pid)}/fighters/{urllib.parse.quote(fkey)}/align-vanilla-geometry",
            body,
        )

    def generate_alt_skin(
        self,
        pid: str,
        fkey: str,
        target_color_slot: int = 1,
        *,
        preset: str = "kof_blue",
        hue_shift: float | None = None,
        sat_scale: float | None = None,
        val_scale: float | None = None,
        protect_skin: bool | None = None,
        protect_hair_gold: bool | None = None,
    ) -> dict[str, Any]:
        """One-click derive a full 2P (`1`), 3P (`2`), or 4P (`3`) alt-color HD skin from P1."""
        body: dict[str, Any] = {
            "target_color_slot": int(target_color_slot),
            "preset": preset,
        }
        if hue_shift is not None:
            body["hue_shift"] = float(hue_shift)
        if sat_scale is not None:
            body["sat_scale"] = float(sat_scale)
        if val_scale is not None:
            body["val_scale"] = float(val_scale)
        if protect_skin is not None:
            body["protect_skin"] = bool(protect_skin)
        if protect_hair_gold is not None:
            body["protect_hair_gold"] = bool(protect_hair_gold)
        return self._req(
            "POST",
            f"/api/v1/projects/{urllib.parse.quote(pid)}/fighters/{urllib.parse.quote(fkey)}/generate-alt-skin",
            body,
        )

    def render_contact_sheet(self, pid: str, fkey: str, out_path: str | Path, *, cols: int = 8, only_modified: bool = False) -> Path:
        raw = self._req(
            "GET",
            f"/api/v1/projects/{urllib.parse.quote(pid)}/fighters/{urllib.parse.quote(fkey)}/contact-sheet.png?cols={cols}&only_modified={1 if only_modified else 0}",
            raw_bytes=True,
        )
        op = Path(out_path)
        op.parent.mkdir(parents=True, exist_ok=True)
        op.write_bytes(raw)
        return op

    def import_portrait(self, pid: str, fkey: str, image_path: str | Path, *, size: int = 256, strip_bg: str = "none") -> dict[str, Any]:
        return self._req(
            "POST",
            f"/api/v1/projects/{urllib.parse.quote(pid)}/fighters/{urllib.parse.quote(fkey)}/portrait",
            {"file_path": str(Path(image_path).resolve()), "size": size, "strip_bg": strip_bg},
        )

    # --- Stages ---
    def import_stage_plane(
        self,
        pid: str,
        stage_id: int,
        plane: str,
        image_path: str | Path,
        *,
        make_seamless: bool = False,
        strip_white: bool = False,
        grade_gamma: float = 1.0,
    ) -> dict[str, Any]:
        return self._req(
            "POST",
            f"/api/v1/projects/{urllib.parse.quote(pid)}/stages/{int(stage_id)}/{plane}",
            {
                "file_path": str(Path(image_path).resolve()),
                "make_seamless": make_seamless, "strip_white": strip_white, "grade_gamma": grade_gamma,
            },
        )

    # --- QA, Build, Export, Install & Live Verify ---
    def audit(self, pid: str) -> dict[str, Any]:
        return self._req("GET", f"/api/v1/projects/{urllib.parse.quote(pid)}/audit")

    def diff(self, pid: str) -> dict[str, Any]:
        return self._req("GET", f"/api/v1/projects/{urllib.parse.quote(pid)}/diff")

    def export_yyhpack(self, pid: str, out_path: str | Path, *, mode: str = "full") -> dict[str, Any]:
        return self._req(
            "POST",
            f"/api/v1/projects/{urllib.parse.quote(pid)}/export",
            {"mode": mode, "out_path": str(Path(out_path).resolve())},
        )

    def install_to_launcher(self, pid: str, *, mode: str = "full", enable: bool = True) -> dict[str, Any]:
        return self._req(
            "POST",
            f"/api/v1/projects/{urllib.parse.quote(pid)}/install",
            {"mode": mode, "enable": enable},
        )

    def playtest(
        self,
        pid: str,
        *,
        fighter_key: str = "",
        opponent_slug: str = "",
        stage_id: int = 0,
        mode: str = "full",
        inspector: bool = True,
        stack_launcher_packs: bool = True,
        action_preset: str = "idle",
        headless_frames: int = 0,
        headless_shot_out: str | Path | None = None,
    ) -> dict[str, Any]:
        return self._req(
            "POST",
            f"/api/v1/projects/{urllib.parse.quote(pid)}/playtest",
            {
                "fighter_key": fighter_key,
                "opponent_slug": opponent_slug,
                "stage_id": stage_id,
                "mode": mode,
                "inspector": inspector,
                "stack_launcher_packs": stack_launcher_packs,
                "action_preset": action_preset,
                "headless_frames": headless_frames,
                "headless_shot_out": str(Path(headless_shot_out).resolve()) if headless_shot_out else "",
            },
        )
