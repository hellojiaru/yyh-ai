# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Zero-Dependency Python Agent SDK for YYH Character Studio REST API (`/api/v1`, v2.0).

Designed so any AI Coding Agent, multimodal agent, or community automation script can
create Original Fighters OR overhaul any of the 11 Vanilla Fighters — importing sprites
(including `preset="ai_concept"`), whole-fighter proportional scaling, tuning physics/native
moves/hitboxes/animations/modular & Skill-Forge 68000 scripts (with static hardware Linter),
symmetric FX packing & Z80 voices, running quantitative quality audits (physique & scanline),
verifying single or Dual-Mod combat + screenshots on snapshot-isolated headless BizHawk,
recording 60fps stereo MP4 showcase videos purely in RAM, exporting copyright-free `.yyhchar`
packages, and installing to the Launcher.

Quickstart (zero server boilerplate via `StudioClient.local()`):
    from character_studio.studio_client import StudioClient

    with StudioClient.local() as api:
        api.create_project("crimson_monk", name="赤拳罗汉", kanji="赤拳", clone_from="azure_fang")
        api.update_skills("crimson_monk", {"rush_combo": {"dash_speed": 4.25, "damage": 9}})
        assert api.quality_audit("crimson_monk")["score"] >= 85
        res = api.run_bizhawk_test("crimson_monk")
        assert res["ok"] and not res["crashed"]
"""
from __future__ import annotations

from contextlib import contextmanager
import json
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Iterator


class StudioClient:
    def __init__(self, base_url: str = "http://127.0.0.1:19940", timeout: float = 150.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    @classmethod
    @contextmanager
    def local(
        cls,
        preferred_url: str = "http://127.0.0.1:19940",
        *,
        reuse_running: bool = True,
        timeout: float = 150.0,
    ) -> Iterator["StudioClient"]:
        """Connect to a live up-to-date local Studio server if available, else spawn a clean
        ephemeral in-process Studio server on an unused localhost port and shut it down on exit."""
        if reuse_running and preferred_url:
            try:
                probe = cls(preferred_url, timeout=2.5)
                meta = probe.meta()
                caps = set(meta.get("capabilities") or meta.get("features") or [])
                if "honest_acceptance_v2.2" in caps:
                    yield cls(preferred_url, timeout=timeout)
                    return
            except Exception:
                pass
        from .server import start_server
        srv = start_server("127.0.0.1", 0)
        port = srv.server_address[1]
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            yield cls(f"http://127.0.0.1:{port}", timeout=timeout)
        finally:
            srv.shutdown()
            srv.server_close()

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

    def meta(self) -> dict[str, Any]:
        return self._req("GET", "/api/v1/meta")

    def openapi(self) -> dict[str, Any]:
        return self._req("GET", "/api/v1/openapi.json")

    def rom_status(self) -> dict[str, Any]:
        return self._req("GET", "/api/v1/rom-status")

    def list_char_mods(self) -> list[dict[str, Any]]:
        return self._req("GET", "/api/v1/char-mods")["mods"]

    def list_vanilla_fighters(self) -> list[dict[str, Any]]:
        """Return all 11 official 1994 fighters (slot 0..10, rom_idx, names, native move summaries)."""
        return self._req("GET", "/api/v1/vanilla-roster")["fighters"]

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

    def create_vanilla_project(
        self,
        pid: str,
        *,
        vanilla_slot: int,
        name: str = "",
        title: str = "",
        author: str = "AI Agent",
        skill_mode: str = "hybrid",
    ) -> dict[str, Any]:
        return self._req("POST", "/api/v1/projects/from-vanilla", {
            "id": pid,
            "vanilla_slot": int(vanilla_slot),
            "name": name,
            "title": title,
            "author": author,
            "skill_mode": skill_mode,
        })

    def update_physics(self, pid: str, **fields: Any) -> dict[str, Any]:
        return self._req("PATCH", f"/api/v1/projects/{pid}/physics", fields)

    def update_native_moves(self, pid: str, **payload: Any) -> dict[str, Any]:
        return self._req("PATCH", f"/api/v1/projects/{pid}/native-moves", payload)

    def get_native_moves(self, pid: str) -> list[dict[str, Any]]:
        """Return decoded real 1994 ROM native special moves (with override_motion/button) for a Vanilla Mod."""
        vi = self.get_project(pid).get("vanilla_info") or {}
        return list(vi.get("native_moves_full") or [])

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

    def import_portrait(
        self,
        pid: str,
        file_path: str | Path,
        *,
        exclude_hud_slots: bool = True,
        add_treasure_border: bool = False,
    ) -> dict[str, Any]:
        return self._req("POST", f"/api/v1/projects/{pid}/portrait", {
            "file_path": str(file_path),
            "exclude_hud_slots": exclude_hud_slots,
            "add_treasure_border": add_treasure_border,
        })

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
        preset: str = "standard",
        fixed_scale: float | None = None,
        exclude_hud_slots: bool | None = None,
        sel_out: bool | None = None,
        despeckle: bool | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "name": name,
            "file_path": str(file_path),
            "mode": mode,
            "target_height": target_height,
            "strip_greenscreen": strip_greenscreen,
            "auto_fit": auto_fit,
            "bind_slots": bind_slots or [],
            "preset": preset,
        }
        if fixed_scale is not None:
            payload["fixed_scale"] = fixed_scale
        if exclude_hud_slots is not None:
            payload["exclude_hud_slots"] = exclude_hud_slots
        if sel_out is not None:
            payload["sel_out"] = sel_out
        if despeckle is not None:
            payload["despeckle"] = despeckle
        return self._req("POST", f"/api/v1/projects/{pid}/frames/import", payload)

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
        modes: list[str] | None = None,
        target_height: int = 68,
        strip_greenscreen: bool = False,
        auto_fit: bool = True,
        preset: str = "standard",
        edge_inset: int | None = None,
        lock_scale: bool | None = None,
        ref_cell_index: int = 0,
        fixed_scale: float | None = None,
        exclude_hud_slots: bool | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "file_path": str(file_path),
            "cols": cols,
            "rows": rows,
            "names": names,
            "mode": mode,
            "target_height": target_height,
            "strip_greenscreen": strip_greenscreen,
            "auto_fit": auto_fit,
            "preset": preset,
            "ref_cell_index": ref_cell_index,
        }
        if modes is not None:
            payload["modes"] = modes
        if edge_inset is not None:
            payload["edge_inset"] = edge_inset
        if lock_scale is not None:
            payload["lock_scale"] = lock_scale
        if fixed_scale is not None:
            payload["fixed_scale"] = fixed_scale
        if exclude_hud_slots is not None:
            payload["exclude_hud_slots"] = exclude_hud_slots
        return self._req("POST", f"/api/v1/projects/{pid}/frames/import-sheet", payload)

    def bind_slots(self, pid: str, slot_to_frame: dict[int | str, str]) -> dict[str, Any]:
        return self._req("PUT", f"/api/v1/projects/{pid}/slots", {"slot_to_frame": {str(k): v for k, v in slot_to_frame.items()}})

    def transform_frame(
        self,
        pid: str,
        name: str,
        *,
        scale: float = 1.0,
        scale_x: float | None = None,
        scale_y: float | None = None,
        target_height: int | None = None,
        dx: int = 0,
        dy: int = 0,
        flip_x: bool = False,
        align: str = "keep_anchor",
        max_tiles: int = 56,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "scale": scale,
            "dx": dx,
            "dy": dy,
            "flip_x": flip_x,
            "align": align,
            "max_tiles": max_tiles,
        }
        if scale_x is not None:
            payload["scale_x"] = scale_x
        if scale_y is not None:
            payload["scale_y"] = scale_y
        if target_height is not None:
            payload["target_height"] = target_height
        return self._req("POST", f"/api/v1/projects/{pid}/frames/{name}/transform", payload)

    def normalize_frames(
        self,
        pid: str,
        *,
        frame_names: list[str] | None = None,
        target_idle_height: int | None = None,
        center_x: int = 56,
        ground_y: int = 78,
        fix_scale_outliers: bool = True,
        center_all: bool = True,
        ground_snap: bool = True,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "center_x": center_x,
            "ground_y": ground_y,
            "fix_scale_outliers": fix_scale_outliers,
            "center_all": center_all,
            "ground_snap": ground_snap,
        }
        if frame_names is not None:
            payload["frame_names"] = frame_names
        if target_idle_height is not None:
            payload["target_idle_height"] = target_idle_height
        return self._req("POST", f"/api/v1/projects/{pid}/frames/normalize-batch", payload)

    def scale_all_frames(
        self,
        pid: str,
        *,
        scale_factor: float | None = None,
        target_stand_height: int | None = None,
        max_tiles_per_frame: int = 56,
        also_autofit_hitboxes: bool = True,
    ) -> dict[str, Any]:
        """Proportionally scale EVERY sprite frame of an Original Fighter (e.g. to match Kuwabara 71px)
        and automatically resync all 181 Treasure hitboxes."""
        payload: dict[str, Any] = {
            "max_tiles_per_frame": int(max_tiles_per_frame),
            "also_autofit_hitboxes": bool(also_autofit_hitboxes),
        }
        if scale_factor is not None:
            payload["scale_factor"] = float(scale_factor)
        if target_stand_height is not None:
            payload["target_stand_height"] = int(target_stand_height)
        return self._req("POST", f"/api/v1/projects/{pid}/frames/scale-all", payload)

    # --- Animations, Hitboxes & Specials ---
    def list_animations(self, pid: str) -> list[dict[str, Any]]:
        return self._req("GET", f"/api/v1/projects/{pid}/animations")["animations"]

    def get_animation(self, pid: str, anim_id: int) -> dict[str, Any]:
        return self._req("GET", f"/api/v1/projects/{pid}/animations/{anim_id}")

    def update_animation(self, pid: str, anim_id: int, keyframes: list[dict[str, Any]]) -> dict[str, Any]:
        return self._req("PUT", f"/api/v1/projects/{pid}/animations/{anim_id}", {"keyframes": keyframes})

    def list_hitboxes(self, pid: str) -> list[dict[str, Any]]:
        return self._req("GET", f"/api/v1/projects/{pid}/hitboxes")["hitboxes"]

    def get_hitbox_info(self, pid: str, hb_id: int) -> dict[str, Any]:
        """Get a hitbox record along with all referencing animations (`anims`, `references`, `is_shared`, `can_isolate`)."""
        return self._req("GET", f"/api/v1/projects/{pid}/hitboxes/{hb_id}")

    def get_hitbox(self, pid: str, hb_id: int) -> dict[str, Any]:
        return self.get_hitbox_info(pid, hb_id)["hitbox"]

    def isolate_hitbox(
        self,
        pid: str,
        hb_id: int,
        anim_id: int,
        *,
        keyframe_indices: list[int] | None = None,
        base_revision: str | None = None,
    ) -> dict[str, Any]:
        """Allocate an isolated hitbox slot cloned from `hb_id` exclusively for `anim_id` (B01 CoW)."""
        payload: dict[str, Any] = {"anim_id": int(anim_id)}
        if keyframe_indices is not None:
            payload["keyframe_indices"] = [int(i) for i in keyframe_indices]
        if base_revision:
            payload["base_revision"] = base_revision
        return self._req("POST", f"/api/v1/projects/{pid}/hitboxes/{hb_id}/isolate", payload)

    def update_hitbox(
        self,
        pid: str,
        hb_id: int,
        data: dict[str, Any] | None = None,
        /,
        target_anim_id: int | None = None,
        allow_shared_edit: bool = False,
        base_revision: str | None = None,
        **fields: Any,
    ) -> dict[str, Any]:
        """Update a Treasure hitbox slot. On shared slots, pass `target_anim_id` to auto-isolate exclusively for that move,
        or `allow_shared_edit=True` to explicitly confirm linked multi-move modification (B01)."""
        payload: dict[str, Any] = {}
        if isinstance(data, dict):
            payload.update(data)
        payload.update(fields)
        if target_anim_id is not None:
            payload["target_anim_id"] = int(target_anim_id)
        if allow_shared_edit:
            payload["allow_shared_edit"] = True
        if base_revision:
            payload["base_revision"] = base_revision
        return self._req("PUT", f"/api/v1/projects/{pid}/hitboxes/{hb_id}", payload)

    def autofit_hitboxes(
        self,
        pid: str,
        *,
        hb_ids: list[int] | None = None,
        fit_pushbox: bool = True,
        fit_hurtboxes: bool = True,
        fit_attack_boxes: bool = True,
        fit_guard_boxes: bool = True,
        preserve_damage: bool = True,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "fit_pushbox": fit_pushbox,
            "fit_hurtboxes": fit_hurtboxes,
            "fit_attack_boxes": fit_attack_boxes,
            "fit_guard_boxes": fit_guard_boxes,
            "preserve_damage": preserve_damage,
        }
        if hb_ids is not None:
            payload["hb_ids"] = hb_ids
        return self._req("POST", f"/api/v1/projects/{pid}/hitboxes/auto-fit", payload)

    def autofit_hitbox(
        self,
        pid: str,
        hb_id: int,
        *,
        fit_pushbox: bool = True,
        fit_hurtboxes: bool = True,
        fit_attack_boxes: bool = True,
        fit_guard_boxes: bool = True,
    ) -> dict[str, Any]:
        return self._req("POST", f"/api/v1/projects/{pid}/hitboxes/{hb_id}/auto-fit", {
            "fit_pushbox": fit_pushbox,
            "fit_hurtboxes": fit_hurtboxes,
            "fit_attack_boxes": fit_attack_boxes,
            "fit_guard_boxes": fit_guard_boxes,
        })

    def get_skills(self, pid: str) -> dict[str, Any]:
        return self._req("GET", f"/api/v1/projects/{pid}/skills")["skills"]

    def update_skills(self, pid: str, patch: dict[str, Any]) -> dict[str, Any]:
        return self._req("PATCH", f"/api/v1/projects/{pid}/skills", patch)

    # --- Programmable 68000 Skill-Forge v1.8/v1.9 (Hardcore Custom Mechanics API) ---
    def skill_forge_catalog(self) -> dict[str, Any]:
        """Fetch all 10 conditions, 12 68000 primitives, 21 ROM native FX IDs, and 6 presets."""
        return self._req("GET", "/api/v1/skill-forge/catalog")

    def validate_skill_script(
        self,
        script: dict[str, Any] | None = None,
        *,
        preset: str | None = None,
    ) -> dict[str, Any]:
        """Dry-run validate and test-compile a `custom_script` JSON payload to 68000 machine code."""
        payload: dict[str, Any] = {}
        if script is not None:
            payload["script"] = script
        if preset:
            payload["preset"] = preset
        return self._req("POST", "/api/v1/skill-forge/validate", payload)

    def install_skill_script(
        self,
        pid: str,
        skill_key: str,
        *,
        preset: str | None = None,
        script: dict[str, Any] | None = None,
        name: str | None = None,
        cmd_motion: str | None = None,
        cmd_button: str | None = None,
        sp_cost: int | None = None,
        anim_id: int | None = None,
        fx_sprite: str | None = None,
        damage: int | None = None,
        hit_effect: str | None = None,
        box_scale: str | None = None,
        require_low_hp: bool | None = None,
        voice_slot: int | None = None,
        enabled: bool = True,
        apply_preset_defaults: bool = True,
        auto_hybrid: bool = True,
    ) -> dict[str, Any]:
        """Install a programmable 68000 Skill-Forge script or preset onto any skill slot."""
        payload: dict[str, Any] = {
            "enabled": enabled,
            "apply_preset_defaults": apply_preset_defaults,
            "auto_hybrid": auto_hybrid,
        }
        for k, v in (
            ("preset", preset),
            ("script", script),
            ("name", name),
            ("cmd_motion", cmd_motion),
            ("cmd_button", cmd_button),
            ("sp_cost", sp_cost),
            ("anim_id", anim_id),
            ("fx_sprite", fx_sprite),
            ("damage", damage),
            ("hit_effect", hit_effect),
            ("box_scale", box_scale),
            ("require_low_hp", require_low_hp),
            ("voice_slot", voice_slot),
        ):
            if v is not None:
                payload[k] = v
        return self._req("POST", f"/api/v1/projects/{pid}/skills/{skill_key}/script", payload)

    def lint_skills(self, pid: str) -> dict[str, Any]:
        """Run the Skill-Forge static Mega Drive hardware Linter on all skills in `pid`."""
        return self._req("GET", f"/api/v1/projects/{pid}/skills/lint")

    # --- Skill FX Sprite Workshop (8 Customizable FX Slots + 6 Visual Styles + Hardware Mirror Packing) ---
    def list_fx(self, pid: str, pal: str = "p1") -> dict[str, Any]:
        return self._req("GET", f"/api/v1/projects/{pid}/fx?pal={pal}")

    def update_fx_style(
        self,
        pid: str,
        *,
        global_style: str | None = None,
        slot_styles: dict[str, str] | None = None,
        slot_symmetry: dict[str, str] | None = None,
        apply_to_all: bool = True,
        clear_custom: bool = False,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"apply_to_all": apply_to_all, "clear_custom": clear_custom}
        if global_style:
            payload["global_style"] = global_style
        if slot_styles:
            payload["slot_styles"] = slot_styles
        if slot_symmetry:
            payload["slot_symmetry"] = slot_symmetry
        return self._req("PATCH", f"/api/v1/projects/{pid}/fx", payload)

    def import_fx_png(
        self,
        pid: str,
        fx_key: str,
        file_path: str | Path,
        *,
        strip_greenscreen: bool = False,
    ) -> dict[str, Any]:
        return self._req("POST", f"/api/v1/projects/{pid}/fx/{fx_key}/import", {
            "file_path": str(file_path),
            "strip_greenscreen": strip_greenscreen,
        })

    def reset_fx_slot(self, pid: str, fx_key: str) -> dict[str, Any]:
        return self._req("DELETE", f"/api/v1/projects/{pid}/fx/{fx_key}")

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

    # --- Validation, Quality Audit, Visual Preview, Build, Smoke Test, Export ---
    def quality_audit(self, pid: str) -> dict[str, Any]:
        return self._req("GET", f"/api/v1/projects/{pid}/quality-audit")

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

    def install_mod_to_launcher(self, pid: str, activate: bool = False) -> dict[str, Any]:
        return self._req("POST", f"/api/v1/projects/{pid}/install-mod", {"activate": activate})

    def export_and_install(self, pid: str, activate: bool = False) -> dict[str, Any]:
        """Export `.yyhchar` to `build/{pid}.yyhchar` AND install the exact same bytes into Launcher `char_mods/`."""
        return self._req("POST", f"/api/v1/projects/{pid}/export-and-install", {"activate": activate})

    def create_snapshot(self, pid: str, label: str = "手动快照", note: str = "") -> dict[str, Any]:
        res = self._req("POST", f"/api/v1/projects/{pid}/snapshots", {"label": label, "note": note})
        snap = res.get("snapshot") if isinstance(res.get("snapshot"), dict) else {}
        return {**res, **snap}

    def list_snapshots(self, pid: str) -> list[dict[str, Any]]:
        return self._req("GET", f"/api/v1/projects/{pid}/snapshots")["snapshots"]

    def restore_snapshot(self, pid: str, snapshot_id: str) -> dict[str, Any]:
        return self._req("POST", f"/api/v1/projects/{pid}/snapshots/{snapshot_id}/restore", {})

    def get_review(self, pid: str) -> dict[str, Any]:
        return self._req("GET", f"/api/v1/projects/{pid}/review")["review"]

    def update_review(self, pid: str, **patch: Any) -> dict[str, Any]:
        return self._req("PATCH", f"/api/v1/projects/{pid}/review", patch)

    def submit_feedback(self, pid: str, **payload: Any) -> dict[str, Any]:
        return self._req("POST", f"/api/v1/projects/{pid}/review/feedback", payload)

    def submit_agent_result(self, pid: str, **payload: Any) -> dict[str, Any]:
        return self._req("POST", f"/api/v1/projects/{pid}/agent-result", payload)

    def compare_animation(self, pid: str, anim_id: int, snapshot_id: str | None = None) -> dict[str, Any]:
        qs = f"?snapshot_id={urllib.parse.quote(str(snapshot_id))}" if snapshot_id else ""
        return self._req("GET", f"/api/v1/projects/{pid}/animations/{int(anim_id)}/compare{qs}")

    def build_task(self, **payload: Any) -> dict[str, Any]:
        return self._req("POST", "/api/v1/task/build", payload)

    def auto_acceptance(
        self,
        pid: str,
        *,
        opponent_slot: int | None = None,
        opponent_mod_id: str | None = None,
        base_rom: str | None = None,
        timeout_sec: int = 160,
        run_emulator: bool = True,
        scope: str | None = None,
        focus_anim_id: int | None = None,
        backend: str = "auto",
        acceptance_intent: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """One-call honest acceptance gate: technical + content integrity + scenario runner."""
        body: dict[str, Any] = {
            "timeout_sec": timeout_sec,
            "run_emulator": run_emulator,
            "backend": backend,
        }
        if opponent_slot is not None:
            body["opponent_slot"] = opponent_slot
        if opponent_mod_id:
            body["opponent_mod_id"] = opponent_mod_id
        if base_rom:
            body["base_rom"] = base_rom
        if scope:
            body["scope"] = scope
        if focus_anim_id is not None:
            body["focus_anim_id"] = int(focus_anim_id)
        if isinstance(acceptance_intent, dict) and acceptance_intent:
            body["acceptance_intent"] = acceptance_intent
        return self._req("POST", f"/api/v1/projects/{pid}/auto-acceptance", body)

    def smoke_test(self, pid: str, frames: int = 95, base_rom: str | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {"frames": frames}
        if base_rom:
            payload["base_rom"] = base_rom
        return self._req("POST", f"/api/v1/projects/{pid}/smoke-test", payload)

    def run_native_test(
        self,
        pid: str,
        *,
        scenarios: list[dict[str, Any]] | None = None,
        opponent_slot: int | None = None,
        opponent_mod_id: str | None = None,
        screenshot_dir: str | Path | None = None,
        stage_id: int = 6,
        base_rom: str | None = None,
        timeout_sec: int = 120,
    ) -> dict[str, Any]:
        """Run combat scenarios purely in RAM via windowless `native_libretro` (ZERO ROM modified, ZERO windows!)."""
        payload: dict[str, Any] = {"timeout_sec": int(timeout_sec), "stage_id": int(stage_id)}
        if scenarios is not None:
            payload["scenarios"] = scenarios
        if opponent_slot is not None:
            payload["opponent_slot"] = int(opponent_slot)
        if opponent_mod_id:
            payload["opponent_mod_id"] = str(opponent_mod_id)
        if screenshot_dir is not None:
            payload["screenshot_dir"] = str(screenshot_dir)
        if base_rom:
            payload["base_rom"] = str(base_rom)
        return self._req("POST", f"/api/v1/projects/{pid}/native-test", payload)

    def run_bizhawk_test(
        self,
        pid: str,
        *,
        scenarios: list[dict[str, Any]] | None = None,
        opponent_slot: int | None = None,
        opponent_mod_id: str | None = None,
        screenshot_dir: str | Path | None = None,
        base_rom: str | None = None,
        timeout_sec: int = 120,
    ) -> dict[str, Any]:
        """[RETIRED] BizHawk is permanently disabled; use `run_native_test()` or `auto_acceptance()` instead."""
        raise RuntimeError(
            "BizHawk 已彻底停用，请改用纯内存无窗口原生核 `run_native_test()` 或 `auto_acceptance()`。"
        )

    def record_showcase_video(
        self,
        pid: str,
        *,
        scenarios: list[dict[str, Any]] | None = None,
        opponent_slot: int | None = None,
        opponent_mod_id: str | None = None,
        draw_hitboxes: bool = False,
        scale: int = 4,
        out_mp4_path: str | Path | None = None,
        base_rom: str | None = None,
        timeout_sec: int = 120,
    ) -> dict[str, Any]:
        """Record a crisp 60fps stereo MP4 showcase video (4x nearest-neighbor, CJK move banners, optional live
        68000 hitbox overlay, single or Dual-Mod 3MB/4MB) purely in RAM via `genesis_plus_gx_hd.dll`."""
        payload: dict[str, Any] = {
            "draw_hitboxes": bool(draw_hitboxes),
            "scale": int(scale),
            "timeout_sec": int(timeout_sec),
        }
        if scenarios is not None:
            payload["scenarios"] = scenarios
        if opponent_slot is not None:
            payload["opponent_slot"] = int(opponent_slot)
        if opponent_mod_id:
            payload["opponent_mod_id"] = str(opponent_mod_id)
        if out_mp4_path is not None:
            payload["out_mp4_path"] = str(out_mp4_path)
        if base_rom:
            payload["base_rom"] = str(base_rom)
        return self._req("POST", f"/api/v1/projects/{pid}/record-showcase", payload)

    def playtest(
        self,
        pid: str,
        mode: str = "training",
        base_rom: str | None = None,
        opponent_mod_id: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"mode": mode}
        if base_rom:
            payload["base_rom"] = base_rom
        if opponent_mod_id:
            payload["opponent_mod_id"] = opponent_mod_id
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
