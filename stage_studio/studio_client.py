# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
"""Zero-Dependency Python SDK for YYH Stage Studio Agent REST API (`http://127.0.0.1:19970/api/v1`)."""
from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


class StageStudioClient:
    """Thin client wrapper around YYH Stage Studio `/api/v1/*` endpoints."""

    def __init__(self, base_url: str = "http://127.0.0.1:19970", timeout: int = 90) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _req(self, method: str, path: str, body: dict[str, Any] | None = None, *, raw: bool = False) -> Any:
        url = f"{self.base_url}{path}"
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json; charset=utf-8"} if data is not None else {}
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                payload = resp.read()
                return payload if raw else json.loads(payload.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            msg = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"HTTP {exc.code} {method} {path}: {msg}") from exc

    def health(self) -> dict[str, Any]:
        return self._req("GET", "/api/v1/health")

    def catalog(self) -> dict[str, Any]:
        return self._req("GET", "/api/v1/catalog")

    def agent_guide(self) -> dict[str, Any]:
        return self._req("GET", "/api/v1/agent-guide")

    def list_projects(self) -> list[dict[str, Any]]:
        return self._req("GET", "/api/v1/projects")["projects"]

    def create_project(
        self,
        pid: str,
        *,
        name_zh: str = "",
        name_en: str = "",
        author: str = "Community",
        theme_id: str = "volcanic_caldera",
        generate_art: bool = True,
        overwrite: bool = False,
    ) -> dict[str, Any]:
        return self._req("POST", "/api/v1/projects", {
            "id": pid,
            "name_zh": name_zh,
            "name_en": name_en,
            "author": author,
            "theme_id": theme_id,
            "generate_art": generate_art,
            "overwrite": overwrite,
        })

    def get_project(self, pid: str) -> dict[str, Any]:
        return self._req("GET", f"/api/v1/projects/{pid}")

    def update_config(self, pid: str, patch: dict[str, Any]) -> dict[str, Any]:
        return self._req("PATCH", f"/api/v1/projects/{pid}", patch)

    def delete_project(self, pid: str) -> dict[str, Any]:
        return self._req("DELETE", f"/api/v1/projects/{pid}")

    def generate_theme(self, pid: str, theme_id: str, *, apply_visual: bool = True, apply_rules_and_gimmicks: bool = True) -> dict[str, Any]:
        return self._req("POST", f"/api/v1/projects/{pid}/generate-theme", {
            "theme_id": theme_id,
            "apply_visual": apply_visual,
            "apply_rules_and_gimmicks": apply_rules_and_gimmicks,
        })

    def upload_layer(
        self,
        pid: str,
        layer: str,
        image_path: str | Path,
        *,
        auto_resize: bool = True,
        make_seamless: bool = False,
        strip_sky: str = "none",
    ) -> dict[str, Any]:
        b64 = base64.b64encode(Path(image_path).read_bytes()).decode("ascii")
        return self._req("POST", f"/api/v1/projects/{pid}/layers/{layer}", {
            "png_b64": b64,
            "auto_resize": auto_resize,
            "make_seamless": make_seamless,
            "strip_sky": strip_sky,
        })

    def process_layer(self, pid: str, layer: str, op: str, **kwargs: Any) -> dict[str, Any]:
        return self._req("POST", f"/api/v1/projects/{pid}/layers/{layer}/process", {"op": op, **kwargs})

    def generate_bgm(self, pid: str, theme_id: str | None = None, duration_sec: float = 8.0) -> dict[str, Any]:
        return self._req("POST", f"/api/v1/projects/{pid}/bgm/generate", {
            "theme_id": theme_id,
            "duration_sec": duration_sec,
        })

    def upload_bgm(self, pid: str, wav_path: str | Path, bgm_mode: str = "mix") -> dict[str, Any]:
        p = Path(wav_path)
        b64 = base64.b64encode(p.read_bytes()).decode("ascii")
        return self._req("POST", f"/api/v1/projects/{pid}/bgm", {
            "wav_b64": b64,
            "filename": p.name,
            "bgm_mode": bgm_mode,
        })

    def audit(self, pid: str) -> dict[str, Any]:
        return self._req("GET", f"/api/v1/projects/{pid}/audit")

    def playtest(
        self,
        pid: str,
        *,
        p1_slug: str = "yusuke",
        p2_slug: str = "toguro",
        headless: bool = True,
        headless_frames: int = 365,
        headless_shot_out: str | Path | None = None,
        inspector: bool = True,
    ) -> dict[str, Any]:
        return self._req("POST", f"/api/v1/projects/{pid}/playtest", {
            "p1_slug": p1_slug,
            "p2_slug": p2_slug,
            "headless": headless,
            "headless_frames": headless_frames,
            "headless_shot_out": str(headless_shot_out) if headless_shot_out else None,
            "inspector": inspector,
        })

    def export_yyhstage(self, pid: str, out_path: str | Path) -> Path:
        raw = self._req("GET", f"/api/v1/projects/{pid}/export", raw=True)
        dst = Path(out_path)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(raw)
        return dst

    def import_yyhstage(self, archive_path: str | Path, *, new_project_id: str | None = None, overwrite: bool = False) -> dict[str, Any]:
        b64 = base64.b64encode(Path(archive_path).read_bytes()).decode("ascii")
        return self._req("POST", "/api/v1/projects/import", {
            "archive_b64": b64,
            "new_project_id": new_project_id,
            "overwrite": overwrite,
        })

    def install_to_launcher(self, pid: str, *, enable: bool = True, select_in_launcher: bool = False) -> dict[str, Any]:
        return self._req("POST", f"/api/v1/projects/{pid}/install", {
            "enable": enable,
            "select_in_launcher": select_in_launcher,
        })
