"""Zero-Dependency Python Agent SDK for YYH Character Studio REST API (`/api/v1`).

Designed so any AI Coding Agent, multimodal agent, or community automation script can
create, import sprites, tune hitboxes/animations/skills, validate, visually inspect,
compile, and hardware-test custom Mega Drive fighters in just a few lines of Python.

Example:
    from character_studio.studio_client import StudioClient

    api = StudioClient("http://127.0.0.1:19940")
    api.create_project("crimson_monk", name="赤拳罗汉", kanji="赤拳", clone_from="azure_fang")
    api.update_hitbox("crimson_monk", 44, attack_hdr={"damage": 12, "chip_stun": 4, "hit_prop": 12, "hit_flag": 16})
    api.update_skills("crimson_monk", {"rush_combo": {"dash_speed": 4.25, "wave_damage": 9}})
    assert api.validate("crimson_monk")["ok"]
    rep = api.build("crimson_monk")
    smoke = api.smoke_test("crimson_monk")
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


class StudioClient:
    def __init__(self, base_url: str = "http://127.0.0.1:19940", timeout: float = 120.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _req(self, method: str, path: str, body: Any = None, expect_json: bool = True) -> Any:
        url = f"{self.base_url}{path}"
        data = None
        headers: dict[str, str] = {}
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read()
                return json.loads(raw.decode("utf-8")) if expect_json else raw
        except urllib.error.HTTPError as e:
            err_txt = e.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"Studio API {method} {path} failed ({e.code}): {err_txt}") from e

    # --- Discovery & Compliance ---
    def agent_guide(self) -> dict[str, Any]:
        return self._req("GET", "/api/v1/agent-guide")

    def openapi(self) -> dict[str, Any]:
        return self._req("GET", "/api/v1/openapi.json")

    def rom_status(self) -> dict[str, Any]:
        return self._req("GET", "/api/v1/rom-status")

    def list_char_mods(self) -> list[dict[str, Any]]:
        return self._req("GET", "/api/v1/char-mods")["mods"]

    # --- Projects ---
    def list_projects(self) -> list[dict[str, Any]]:
        return self._req("GET", "/api/v1/projects")["projects"]

    def get_project(self, pid: str) -> dict[str, Any]:
        return self._req("GET", f"/api/v1/projects/{pid}")

    def create_project(
        self,
        pid: str,
        *,
        name: str,
        kanji: str = "",
        title: str = "社区原创斗士",
        author: str = "AI Agent",
        clone_from: str = "azure_fang",
    ) -> dict[str, Any]:
        return self._req("POST", "/api/v1/projects", {
            "id": pid,
            "name": name,
            "kanji": kanji or name[:2],
            "title": title,
            "author": author,
            "clone_from": clone_from,
        })

    def delete_project(self, pid: str) -> dict[str, Any]:
        return self._req("DELETE", f"/api/v1/projects/{pid}")

    def update_profile(self, pid: str, **fields: Any) -> dict[str, Any]:
        return self._req("PATCH", f"/api/v1/projects/{pid}/profile", fields)

    # --- Palettes & HUD ---
    def set_palettes(
        self,
        pid: str,
        *,
        p1: list[list[int]] | None = None,
        p2: list[list[int]] | None = None,
        p3: list[list[int]] | None = None,
        p4: list[list[int]] | None = None,
        auto_generate_alt: bool = False,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"auto_generate_alt": auto_generate_alt}
        if p1 is not None: payload["p1"] = p1
        if p2 is not None: payload["p2"] = p2
        if p3 is not None: payload["p3"] = p3
        if p4 is not None: payload["p4"] = p4
        return self._req("PUT", f"/api/v1/projects/{pid}/palettes", payload)

    def import_portrait(self, pid: str, file_path: str | Path) -> dict[str, Any]:
        return self._req("POST", f"/api/v1/projects/{pid}/portrait", {"file_path": str(file_path)})

    def generate_kanji(self, pid: str, text: str) -> dict[str, Any]:
        return self._req("POST", f"/api/v1/projects/{pid}/kanji", {"text": text})

    # --- Sprites ---
    def list_frames(self, pid: str) -> dict[str, Any]:
        return self._req("GET", f"/api/v1/projects/{pid}/frames")

    def import_frame(
        self,
        pid: str,
        name: str,
        file_path: str | Path,
        *,
        mode: str = "ground",
        target_height: int = 68,
        strip_greenscreen: bool = False,
        auto_fit: bool = True,
        bind_slots: list[int] | None = None,
    ) -> dict[str, Any]:
        return self._req("POST", f"/api/v1/projects/{pid}/frames/import", {
            "name": name,
            "file_path": str(file_path),
            "mode": mode,
            "target_height": target_height,
            "strip_greenscreen": strip_greenscreen,
            "auto_fit": auto_fit,
            "bind_slots": bind_slots or [],
        })

    def batch_import_frames(self, pid: str, frames: list[dict[str, Any]]) -> dict[str, Any]:
        return self._req("POST", f"/api/v1/projects/{pid}/frames/batch-import", {"frames": frames})

    def import_sprite_sheet(
        self,
        pid: str,
        file_path: str | Path,
        cols: int,
        rows: int,
        names: list[str],
        *,
        mode: str = "ground",
        target_height: int = 68,
        strip_greenscreen: bool = False,
        auto_fit: bool = True,
    ) -> dict[str, Any]:
        return self._req("POST", f"/api/v1/projects/{pid}/frames/import-sheet", {
            "file_path": str(file_path),
            "cols": cols,
            "rows": rows,
            "names": names,
            "mode": mode,
            "target_height": target_height,
            "strip_greenscreen": strip_greenscreen,
            "auto_fit": auto_fit,
        })

    def bind_slots(self, pid: str, slot_to_frame: dict[int | str, str]) -> dict[str, Any]:
        return self._req("PUT", f"/api/v1/projects/{pid}/slots", {"slot_to_frame": {str(k): v for k, v in slot_to_frame.items()}})

    # --- Animations, Hitboxes & Specials ---
    def list_animations(self, pid: str) -> list[dict[str, Any]]:
        return self._req("GET", f"/api/v1/projects/{pid}/animations")["animations"]

    def get_animation(self, pid: str, anim_id: int) -> dict[str, Any]:
        return self._req("GET", f"/api/v1/projects/{pid}/animations/{anim_id}")

    def update_animation(self, pid: str, anim_id: int, keyframes: list[dict[str, Any]]) -> dict[str, Any]:
        return self._req("PUT", f"/api/v1/projects/{pid}/animations/{anim_id}", {"keyframes": keyframes})

    def get_hitbox(self, pid: str, hb_id: int) -> dict[str, Any]:
        return self._req("GET", f"/api/v1/projects/{pid}/hitboxes/{hb_id}")["hitbox"]

    def update_hitbox(self, pid: str, hb_id: int, **fields: Any) -> dict[str, Any]:
        return self._req("PUT", f"/api/v1/projects/{pid}/hitboxes/{hb_id}", fields)

    def get_skills(self, pid: str) -> dict[str, Any]:
        return self._req("GET", f"/api/v1/projects/{pid}/skills")["skills"]

    def update_skills(self, pid: str, patch: dict[str, Any]) -> dict[str, Any]:
        return self._req("PATCH", f"/api/v1/projects/{pid}/skills", patch)

    # --- Voices & SFX (Z80 4-bit DPCM Bank @ 0x002D0000) ---
    def list_voices(self, pid: str) -> dict[str, Any]:
        return self._req("GET", f"/api/v1/projects/{pid}/voices")

    def import_voice(
        self,
        pid: str,
        slot: int,
        file_path: str | Path,
        **params: Any,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"file_path": str(file_path), **params}
        return self._req("POST", f"/api/v1/projects/{pid}/voices/{int(slot)}", payload)

    def batch_import_voices(self, pid: str, voices: list[dict[str, Any]]) -> dict[str, Any]:
        return self._req("POST", f"/api/v1/projects/{pid}/voices/batch-import", {"voices": voices})

    def update_voice_params(self, pid: str, slot: int, **params: Any) -> dict[str, Any]:
        return self._req("PATCH", f"/api/v1/projects/{pid}/voices/{int(slot)}", params)

    def delete_voice(self, pid: str, slot: int) -> dict[str, Any]:
        return self._req("DELETE", f"/api/v1/projects/{pid}/voices/{int(slot)}")

    def synth_default_voices(self, pid: str, only_empty: bool = False) -> dict[str, Any]:
        return self._req("POST", f"/api/v1/projects/{pid}/voices/synth-defaults", {"only_empty": only_empty})

    def download_voice_wav(self, pid: str, slot: int, out_path: str | Path, mode: str = "dpcm") -> Path:
        raw = self._req("GET", f"/api/v1/projects/{pid}/voices/{int(slot)}/audio.wav?mode={mode}", expect_json=False)
        p = Path(out_path)
        p.write_bytes(raw)
        return p

    # --- Validation, Visual Preview, Build, Smoke Test, Export ---
    def validate(self, pid: str) -> dict[str, Any]:
        return self._req("GET", f"/api/v1/projects/{pid}/validate")

    def render_contact_sheet(self, pid: str, out_path: str | Path, pal: str = "p1") -> Path:
        raw = self._req("GET", f"/api/v1/projects/{pid}/render-sheet?pal={pal}", expect_json=False)
        p = Path(out_path)
        p.write_bytes(raw)
        return p

    def render_anim_preview(self, pid: str, anim_id: int, out_path: str | Path, pal: str = "p1", boxes: bool = True) -> Path:
        raw = self._req(
            "GET",
            f"/api/v1/projects/{pid}/animations/{anim_id}/preview.png?pal={pal}&boxes={1 if boxes else 0}",
            expect_json=False,
        )
        p = Path(out_path)
        p.write_bytes(raw)
        return p

    def verify_mod(self, pid: str, base_rom: str | None = None) -> dict[str, Any]:
        return self._req("POST", f"/api/v1/projects/{pid}/verify-mod", {"base_rom": base_rom} if base_rom else {})

    def build(self, pid: str, base_rom: str | None = None) -> dict[str, Any]:
        """Backward-compatible alias for `verify_mod()` (ZERO modified ROMs written to disk!)."""
        return self.verify_mod(pid, base_rom=base_rom)

    def install_mod_to_launcher(self, pid: str, activate: bool = True) -> dict[str, Any]:
        return self._req("POST", f"/api/v1/projects/{pid}/install-mod", {"activate": activate})

    def smoke_test(self, pid: str, frames: int = 95, base_rom: str | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {"frames": frames}
        if base_rom:
            payload["base_rom"] = base_rom
        return self._req("POST", f"/api/v1/projects/{pid}/smoke-test", payload)

    def playtest(self, pid: str, mode: str = "training", base_rom: str | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {"mode": mode}
        if base_rom:
            payload["base_rom"] = base_rom
        return self._req("POST", f"/api/v1/projects/{pid}/playtest", payload)

    def export_yyhchar(self, pid: str, out_path: str | Path) -> Path:
        raw = self._req("GET", f"/api/v1/projects/{pid}/export", expect_json=False)
        p = Path(out_path)
        p.write_bytes(raw)
        return p

    def import_yyhchar(self, file_path: str | Path, override_id: str | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {"file_path": str(file_path)}
        if override_id:
            payload["id"] = override_id
        return self._req("POST", "/api/v1/projects/import", payload)
