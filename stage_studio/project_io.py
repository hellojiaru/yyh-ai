# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
"""Project Manager, Quality Auditor, .yyhstage Packager, Launcher Installer & Live OpenGL 3.3 Playtest."""
from __future__ import annotations

import atexit
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import wave
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from . import (
    GIMMICK_TYPE_MAP,
    GIMMICK_TYPES,
    HD_PACKS_DIR,
    PROJECTS_DIR,
    REPO_DIR,
    STAGE_MODS_DIR,
    STAGE_THEME_MAP,
    STAGE_THEMES,
    VALID_WEATHER_IDS,
    VANILLA_STAGE_MAP,
    VANILLA_STAGES,
    WEATHER_TYPES,
    __version__,
    default_stage_config,
)
from .stage_gen import (
    STAGE_H,
    STAGE_W,
    generate_procedural_stage,
    generate_theme_bgm_wav,
    generate_thumbnail,
    grade_stage_image,
    make_seamless_horizontal,
    measure_horizontal_seam_delta,
    render_safe_zone_blueprint,
    strip_sky_background,
)
from character_studio.storage_core import (
    RevisionConflictError,
    atomic_write_bytes,
    atomic_write_json,
    create_project_snapshot,
    list_project_snapshots,
    load_project_review,
    project_write_lock,
    restore_project_snapshot,
    save_project_review,
    sync_project_revision,
    three_way_merge,
)

try:
    from scripts.platform_runtime import find_ffmpeg as _pr_find_ffmpeg, resolve_hd_client_lib as _resolve_hd_lib
    HD_DLL = _resolve_hd_lib(REPO_DIR)
except Exception:
    _pr_find_ffmpeg = None
    HD_DLL = REPO_DIR / "hd_client" / "bin" / ("yyh_hd.dll" if sys.platform == "win32" else ("libyyh_hd.dylib" if sys.platform == "darwin" else "libyyh_hd.so"))
USER_SETTINGS_PATH = REPO_DIR / "user_settings.json"
_DEFAULT_PROJECTS_DIR = PROJECTS_DIR
_DEFAULT_STAGE_MODS_DIR = STAGE_MODS_DIR
_DEFAULT_USER_SETTINGS_PATH = USER_SETTINGS_PATH


def get_projects_dir() -> Path:
    if PROJECTS_DIR != _DEFAULT_PROJECTS_DIR:
        return PROJECTS_DIR
    env = os.environ.get("YYH_STAGE_PROJECTS_DIR", "").strip()
    return Path(env) if env else PROJECTS_DIR


def get_stage_mods_dir() -> Path:
    if STAGE_MODS_DIR != _DEFAULT_STAGE_MODS_DIR:
        return STAGE_MODS_DIR
    env = os.environ.get("YYH_STAGE_MODS_DIR", "").strip()
    return Path(env) if env else STAGE_MODS_DIR


def get_user_settings_path() -> Path:
    if USER_SETTINGS_PATH != _DEFAULT_USER_SETTINGS_PATH:
        return USER_SETTINGS_PATH
    env = os.environ.get("YYH_USER_SETTINGS_PATH", "").strip()
    return Path(env) if env else USER_SETTINGS_PATH


def _write_user_settings_atomic(settings_path: Path, settings: dict[str, Any]) -> None:
    atomic_write_json(settings_path, settings)

FORBIDDEN_EXTS: frozenset[str] = frozenset({
    ".exe", ".dll", ".bat", ".cmd", ".ps1", ".vbs", ".js", ".py", ".sh", ".so", ".dylib", ".msi", ".com", ".scr",
})
ROM_FORBIDDEN_EXTS: frozenset[str] = frozenset({
    ".gen", ".smd", ".rom", ".iso", ".cue", ".chd", ".sfc", ".smc", ".nes", ".gba", ".nds",
})

FIGHTER_SLUG_TO_ROM_IDX: dict[str, int] = {
    "genkai": 1, "kurama": 2, "kuwabara": 3, "yusuke": 4, "hiei": 5,
    "sensui": 6, "jin": 7, "itsuki": 8, "elder_toguro": 9, "chu": 10, "toguro": 11,
}


def sanitize_id(raw: str, default: str = "custom_stage") -> str:
    s = re.sub(r"[^a-zA-Z0-9._-]+", "_", str(raw or "").strip()).strip("._-")
    return s[:64] or default


def project_dir(pid: str) -> Path:
    return get_projects_dir() / sanitize_id(pid)


def _save_pil_png_atomic(img: Image.Image, target: Path) -> None:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    atomic_write_bytes(target, buf.getvalue())


STAGE_ASSET_REL_PATHS: tuple[str, ...] = (
    "plane_b.png",
    "plane_a.png",
    "overlay.png",
    "thumbnail.png",
    "bgm.wav",
)


def _sync_stage_revision(pd: Path, cfg: dict[str, Any] | None = None, *, force_bump: bool = False) -> dict[str, Any]:
    if cfg is None:
        sj = pd / "stage.json"
        if sj.is_file():
            cfg = normalize_stage_config(json.loads(sj.read_text(encoding="utf-8")), pd.name)
        else:
            cfg = {}
    return sync_project_revision(pd, cfg, STAGE_ASSET_REL_PATHS, force_bump=force_bump)


def _now_str() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _parse_rgb_any(val: Any, default: list[float]) -> list[float]:
    if isinstance(val, str):
        s = val.strip().lstrip("#")
        if len(s) == 6:
            try:
                v = int(s, 16)
                return [round(((v >> 16) & 0xFF) / 255.0, 4), round(((v >> 8) & 0xFF) / 255.0, 4), round((v & 0xFF) / 255.0, 4)]
            except ValueError:
                pass
    if isinstance(val, (list, tuple)) and len(val) >= 3:
        nums = [float(val[0]), float(val[1]), float(val[2])]
        if max(nums) > 1.5:
            nums = [x / 255.0 for x in nums]
        return [round(max(0.0, min(2.0, x)), 4) for x in nums]
    return list(default)


def _rgb_to_hex(val: Any, default: str = "#38bdf8") -> str:
    if isinstance(val, str) and re.match(r"^#[0-9a-fA-F]{6}$", val.strip()):
        return val.strip().lower()
    rgb = _parse_rgb_any(val, [0.22, 0.74, 0.97])
    r, g, b = [max(0, min(255, int(round(c * 255.0)))) for c in rgb]
    return f"#{r:02x}{g:02x}{b:02x}"


def normalize_stage_config(cfg: dict[str, Any], stage_id: str) -> dict[str, Any]:
    """Sanitize and normalize a stage.json dict so engine + UI + audit always see consistent schema."""
    base = default_stage_config(stage_id, theme_id=str(cfg.get("theme") or ""))
    out = dict(base)
    for k in ("id", "name", "name_en", "version", "author", "description", "description_en", "theme", "created_at", "updated_at"):
        if k in cfg and cfg[k] is not None:
            out[k] = str(cfg[k]).strip() if k not in ("created_at", "updated_at") else str(cfg[k])
    out["id"] = sanitize_id(out.get("id") or stage_id)
    out["name"] = out.get("name") or out["id"]
    out["name_en"] = out.get("name_en") or out["name"]

    bs = int(cfg.get("base_stage_id", base["base_stage_id"]))
    out["base_stage_id"] = bs if bs in VANILLA_STAGE_MAP else 6

    vis_in = cfg.get("visual") if isinstance(cfg.get("visual"), dict) else {}
    vis = dict(base["visual"])
    vis["scroll_a_mul"] = round(max(0.0, min(2.5, float(vis_in.get("scroll_a_mul", vis["scroll_a_mul"])))), 3)
    vis["scroll_b_mul"] = round(max(0.0, min(2.5, float(vis_in.get("scroll_b_mul", vis["scroll_b_mul"])))), 3)
    raw_sov = float(vis_in.get("scroll_overlay_mul", vis.get("scroll_overlay_mul", -1.0)))
    vis["scroll_overlay_mul"] = -1.0 if raw_sov < 0.0 else round(max(0.0, min(2.5, raw_sov)), 3)
    vis["overlay_lock_y"] = bool(vis_in.get("overlay_lock_y", vis.get("overlay_lock_y", True)))
    vis["auto_scroll_b_x"] = round(max(-80.0, min(80.0, float(vis_in.get("auto_scroll_b_x", vis["auto_scroll_b_x"])))), 2)
    vis["ambient_tint"] = _parse_rgb_any(vis_in.get("ambient_tint"), vis["ambient_tint"])
    vis["brightness"] = round(max(0.25, min(2.0, float(vis_in.get("brightness", vis["brightness"])))), 3)
    vis["contrast"] = round(max(0.3, min(2.0, float(vis_in.get("contrast", vis["contrast"])))), 3)
    vis["saturation"] = round(max(0.0, min(2.2, float(vis_in.get("saturation", vis["saturation"])))), 3)
    vis["fog_color"] = _parse_rgb_any(vis_in.get("fog_color"), vis["fog_color"])
    vis["fog_strength"] = round(max(0.0, min(0.85, float(vis_in.get("fog_strength", vis["fog_strength"])))), 3)
    vis["vignette"] = round(max(0.0, min(1.0, float(vis_in.get("vignette", vis["vignette"])))), 3)
    wt = str(vis_in.get("weather_type", vis["weather_type"])).strip().lower()
    vis["weather_type"] = wt if wt in VALID_WEATHER_IDS else "none"
    vis["weather_intensity"] = round(max(0.0, min(2.0, float(vis_in.get("weather_intensity", vis["weather_intensity"])))), 3)
    vis["weather_speed"] = round(max(0.1, min(3.0, float(vis_in.get("weather_speed", vis["weather_speed"])))), 3)
    vis["weather_color"] = _parse_rgb_any(vis_in.get("weather_color"), vis["weather_color"])
    vis["show_zone_overlays"] = bool(vis_in.get("show_zone_overlays", vis["show_zone_overlays"]))
    vis["show_stage_banner"] = bool(vis_in.get("show_stage_banner", vis["show_stage_banner"]))
    out["visual"] = vis

    aud_in = cfg.get("audio") if isinstance(cfg.get("audio"), dict) else {}
    aud = dict(base["audio"])
    bm = str(aud_in.get("bgm_mode", aud["bgm_mode"])).strip().lower()
    aud["bgm_mode"] = bm if bm in ("vanilla", "mix", "override") else "vanilla"
    aud["bgm_volume"] = round(max(0.0, min(1.2, float(aud_in.get("bgm_volume", aud["bgm_volume"])))), 3)
    aud["core_audio_mix"] = round(max(0.0, min(1.0, float(aud_in.get("core_audio_mix", aud["core_audio_mix"])))), 3)
    aud["bgm_filename"] = str(aud_in.get("bgm_filename", aud.get("bgm_filename", ""))).strip()
    out["audio"] = aud

    rul_in = cfg.get("rules") if isinstance(cfg.get("rules"), dict) else {}
    rul = dict(base["rules"])
    lm = str(rul_in.get("lane_mode", rul["lane_mode"])).strip().lower()
    rul["lane_mode"] = lm if lm in ("dual", "single_front", "single_back") else "dual"
    rul["gravity_scale"] = round(max(0.45, min(1.85, float(rul_in.get("gravity_scale", rul["gravity_scale"])))), 3)
    rul["wind_force"] = round(max(-3.5, min(3.5, float(rul_in.get("wind_force", rul["wind_force"])))), 3)
    rul["spirit_regen"] = round(max(-25.0, min(60.0, float(rul_in.get("spirit_regen", rul["spirit_regen"])))), 2)
    rul["hp_regen"] = round(max(-20.0, min(25.0, float(rul_in.get("hp_regen", rul["hp_regen"])))), 2)
    rul["hp_regen_lethal"] = bool(rul_in.get("hp_regen_lethal", rul["hp_regen_lethal"]))
    rul["start_sp_pct"] = max(0, min(100, int(rul_in.get("start_sp_pct", rul["start_sp_pct"]))))
    rul["red_hp_mode"] = bool(rul_in.get("red_hp_mode", rul["red_hp_mode"]))
    al = round(max(0.0, min(0.38, float(rul_in.get("arena_left_pct", rul["arena_left_pct"])))), 3)
    ar = round(max(0.62, min(1.0, float(rul_in.get("arena_right_pct", rul["arena_right_pct"])))), 3)
    rul["arena_left_pct"] = al
    rul["arena_right_pct"] = ar
    out["rules"] = rul

    raw_gims = cfg.get("gimmicks") if isinstance(cfg.get("gimmicks"), list) else []
    gims: list[dict[str, Any]] = []
    for g in raw_gims[:8]:
        if not isinstance(g, dict):
            continue
        gt = str(g.get("type", "")).strip().lower()
        if gt not in GIMMICK_TYPE_MAP:
            continue
        gmeta = GIMMICK_TYPE_MAP[gt]
        x0 = max(0.0, min(0.96, float(g.get("x_min", 0.35))))
        x1 = max(x0 + 0.03, min(1.0, float(g.get("x_max", 0.65))))
        lane = str(g.get("lane", "both")).strip().lower()
        if lane not in ("both", "front", "back"):
            lane = "both"
        iv = max(0, min(3600, int(g.get("interval_frames", 0))))
        af = max(10, min(3600, int(g.get("active_frames", 90))))
        pw = float(g.get("power", gmeta["default_power"]))
        gims.append({
            "enabled": bool(g.get("enabled", True)),
            "type": gt,
            "name": str(g.get("name") or gmeta["name_zh"])[:40],
            "x_min": round(x0, 3),
            "x_max": round(x1, 3),
            "lane": lane,
            "interval_frames": iv,
            "active_frames": af,
            "power": round(pw, 2),
            "color": _rgb_to_hex(g.get("color"), gmeta["default_color"]),
        })
    out["gimmicks"] = gims
    return out


# =============================================================================
# 1. Catalog & Project CRUD
# =============================================================================
def _get_rom_status_safe() -> dict[str, Any]:
    try:
        from character_studio.mod_patcher import get_official_rom_status
        return get_official_rom_status()
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def scan_installed_stage_mods() -> list[dict[str, Any]]:
    """Scan installed `.yyhstage` files under `stage_mods/`."""
    out: list[dict[str, Any]] = []
    mods_dir = get_stage_mods_dir()
    if not mods_dir.is_dir():
        return out
    for fp in sorted(mods_dir.glob("*.yyhstage"), key=lambda p: p.name.lower()):
        try:
            with zipfile.ZipFile(fp, "r") as zf:
                if "stage.json" not in zf.namelist():
                    continue
                d = json.loads(zf.read("stage.json").decode("utf-8"))
                out.append({
                    "id": sanitize_id(d.get("id") or fp.stem),
                    "filename": fp.name,
                    "path": str(fp.resolve()),
                    "name": d.get("name", fp.stem),
                    "name_en": d.get("name_en", d.get("name", fp.stem)),
                    "version": d.get("version", "1.0"),
                    "author": d.get("author", "Community"),
                    "base_stage_id": int(d.get("base_stage_id", 6)),
                    "weather_type": (d.get("visual") or {}).get("weather_type", "none"),
                    "gimmick_count": len(d.get("gimmicks") or []),
                    "has_bgm": "bgm.wav" in zf.namelist(),
                    "size_kb": round(fp.stat().st_size / 1024.0, 1),
                })
        except Exception:
            continue
    return out


def get_studio_catalog() -> dict[str, Any]:
    return {
        "version": __version__,
        "rom_status": _get_rom_status_safe(),
        "hd_client_ready": HD_DLL.is_file(),
        "vanilla_stages": list(VANILLA_STAGES),
        "weather_types": list(WEATHER_TYPES),
        "gimmick_types": list(GIMMICK_TYPES),
        "themes": list(STAGE_THEMES),
        "installed_stage_mods": scan_installed_stage_mods(),
        "projects": list_projects(),
    }


def load_stage_config(pid: str) -> dict[str, Any]:
    pj = project_dir(pid) / "stage.json"
    if not pj.is_file():
        raise FileNotFoundError(f"找不到地图工程 '{pid}'")
    raw = json.loads(pj.read_text(encoding="utf-8"))
    return normalize_stage_config(raw, pid)


def save_stage_config(
    pid: str,
    cfg: dict[str, Any],
    *,
    base_revision: str | None = None,
    base_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    clean_id = sanitize_id(pid)
    pd = project_dir(clean_id)
    pd.mkdir(parents=True, exist_ok=True)
    with project_write_lock(pd):
        norm = normalize_stage_config(cfg, clean_id)
        if base_revision and (pd / "stage.json").is_file():
            cur_cfg = load_stage_config(clean_id)
            cur_rev = _sync_stage_revision(pd, cur_cfg)["revision"]
            if cur_rev != base_revision:
                if base_config is not None:
                    base_norm = normalize_stage_config(base_config, clean_id)
                    merged_cfg, conflicts = three_way_merge(
                        base_norm,
                        cur_cfg,
                        norm,
                    )
                    if conflicts:
                        raise RevisionConflictError(
                            f"保存冲突：{clean_id} 的同一字段已在外部改动",
                            current_revision=cur_rev,
                            base_revision=base_revision,
                            conflicts=conflicts,
                            server_project=cur_cfg,
                        )
                    norm = normalize_stage_config(merged_cfg, clean_id)
                else:
                    raise RevisionConflictError(
                        f"版本冲突：{clean_id} 基准版本 {base_revision} 已落后于 {cur_rev}",
                        current_revision=cur_rev,
                        base_revision=base_revision,
                        conflicts=[{
                            "path": "stage.json",
                            "base": None,
                            "server": cur_rev,
                            "local": base_revision,
                        }],
                        server_project=cur_cfg,
                    )
        if not norm.get("created_at"):
            norm["created_at"] = _now_str()
        norm["updated_at"] = _now_str()
        atomic_write_json(pd / "stage.json", norm)
        _sync_stage_revision(pd, norm)
        return norm


def list_projects() -> list[dict[str, Any]]:
    pdir = get_projects_dir()
    pdir.mkdir(parents=True, exist_ok=True)
    out: list[dict[str, Any]] = []
    for child in sorted(pdir.iterdir(), key=lambda p: p.name.lower()):
        sj = child / "stage.json"
        if not child.is_dir() or not sj.is_file():
            continue
        try:
            cfg = normalize_stage_config(json.loads(sj.read_text(encoding="utf-8")), child.name)
            out.append({
                "id": child.name,
                "name": cfg["name"],
                "name_en": cfg["name_en"],
                "version": cfg["version"],
                "author": cfg["author"],
                "theme": cfg["theme"],
                "base_stage_id": cfg["base_stage_id"],
                "weather_type": cfg["visual"]["weather_type"],
                "gimmick_count": len([g for g in cfg["gimmicks"] if g.get("enabled", True)]),
                "has_plane_b": (child / "plane_b.png").is_file(),
                "has_plane_a": (child / "plane_a.png").is_file(),
                "has_overlay": (child / "overlay.png").is_file(),
                "has_bgm": (child / "bgm.wav").is_file(),
                "updated_at": cfg.get("updated_at", ""),
            })
        except Exception:
            continue
    return out


def create_project(
    pid: str,
    *,
    name_zh: str = "",
    name_en: str = "",
    author: str = "Community",
    theme_id: str = "volcanic_caldera",
    generate_art: bool = True,
    overwrite: bool = False,
) -> dict[str, Any]:
    clean_id = sanitize_id(pid)
    pd = project_dir(clean_id)
    if pd.exists() and not overwrite:
        raise FileExistsError(f"地图工程 '{clean_id}' 已存在（如需覆盖请传 overwrite=True）")
    if pd.exists() and overwrite:
        shutil.rmtree(pd, ignore_errors=True)
    pd.mkdir(parents=True, exist_ok=True)

    eff_theme = theme_id if theme_id in STAGE_THEME_MAP else "volcanic_caldera"
    cfg = default_stage_config(clean_id, name_zh=name_zh, name_en=name_en, author=author, theme_id=eff_theme if theme_id != "blank" else None)
    cfg["created_at"] = _now_str()
    cfg = save_stage_config(clean_id, cfg)

    if generate_art and theme_id != "blank":
        pb, pa, th = generate_procedural_stage(eff_theme)
        _save_pil_png_atomic(pb, pd / "plane_b.png")
        _save_pil_png_atomic(pa, pd / "plane_a.png")
        _save_pil_png_atomic(th, pd / "thumbnail.png")
    elif theme_id == "blank":
        # Create minimal valid starter canvas so preview immediately renders cleanly
        pb = Image.new("RGB", (STAGE_W, STAGE_H), (18, 26, 48))
        pa = Image.new("RGBA", (STAGE_W, STAGE_H), (0, 0, 0, 0))
        _save_pil_png_atomic(pb, pd / "plane_b.png")
        _save_pil_png_atomic(pa, pd / "plane_a.png")
        _save_pil_png_atomic(generate_thumbnail(pb, pa), pd / "thumbnail.png")

    _sync_stage_revision(pd, cfg)
    return get_project_detail(clean_id)


def delete_project(pid: str) -> dict[str, Any]:
    clean_id = sanitize_id(pid)
    pd = project_dir(clean_id)
    if not pd.is_dir():
        raise FileNotFoundError(f"找不到地图工程 '{clean_id}'")
    shutil.rmtree(pd)
    return {"ok": True, "deleted": clean_id}


def _layer_info(p: Path) -> dict[str, Any]:
    if not p.is_file():
        return {"exists": False}
    try:
        with Image.open(p) as im:
            return {
                "exists": True,
                "width": im.width,
                "height": im.height,
                "mode": im.mode,
                "size_kb": round(p.stat().st_size / 1024.0, 1),
                "mtime": int(p.stat().st_mtime * 1000),
            }
    except Exception:
        return {"exists": True, "size_kb": round(p.stat().st_size / 1024.0, 1)}


def _bgm_info(p: Path) -> dict[str, Any]:
    if not p.is_file():
        return {"exists": False}
    info: dict[str, Any] = {"exists": True, "size_kb": round(p.stat().st_size / 1024.0, 1)}
    try:
        with wave.open(str(p), "rb") as wf:
            info["channels"] = wf.getnchannels()
            info["sample_rate"] = wf.getframerate()
            info["duration_sec"] = round(wf.getnframes() / float(max(1, wf.getframerate())), 2)
    except Exception:
        pass
    return info


def get_project_detail(pid: str) -> dict[str, Any]:
    clean_id = sanitize_id(pid)
    cfg = load_stage_config(clean_id)
    pd = project_dir(clean_id)
    rev_state = _sync_stage_revision(pd, cfg)
    return {
        "ok": True,
        "id": clean_id,
        "revision": rev_state["revision"],
        "content_hash": rev_state["content_hash"],
        "config": cfg,
        "layers": {
            "plane_b": _layer_info(pd / "plane_b.png"),
            "plane_a": _layer_info(pd / "plane_a.png"),
            "overlay": _layer_info(pd / "overlay.png"),
            "thumbnail": _layer_info(pd / "thumbnail.png"),
        },
        "bgm": _bgm_info(pd / "bgm.wav"),
        "audit": audit_project(clean_id),
        "review": load_project_review(pd),
        "snapshots": list_project_snapshots(pd),
    }


def create_stage_snapshot(pid: str, label: str = "", source: str = "manual") -> dict[str, Any]:
    clean_id = sanitize_id(pid)
    pd = project_dir(clean_id)
    if not (pd / "stage.json").is_file():
        raise FileNotFoundError(f"找不到地图工程 '{clean_id}'")
    cfg = load_stage_config(clean_id)
    rev_state = _sync_stage_revision(pd, cfg)
    rel_paths = ["stage.json"] + [p for p in STAGE_ASSET_REL_PATHS if (pd / p).is_file()]
    return create_project_snapshot(
        pd,
        revision=rev_state["revision"],
        content_hash=rev_state["content_hash"],
        tracked_rel_paths=rel_paths,
        label=label,
        source=source,
    )


def list_stage_snapshots(pid: str) -> list[dict[str, Any]]:
    clean_id = sanitize_id(pid)
    pd = project_dir(clean_id)
    if not (pd / "stage.json").is_file():
        raise FileNotFoundError(f"找不到地图工程 '{clean_id}'")
    return list_project_snapshots(pd)


def restore_stage_snapshot(pid: str, snapshot_id: str) -> dict[str, Any]:
    clean_id = sanitize_id(pid)
    pd = project_dir(clean_id)
    if not (pd / "stage.json").is_file():
        raise FileNotFoundError(f"找不到地图工程 '{clean_id}'")
    cur_cfg = load_stage_config(clean_id)
    cur_rev = _sync_stage_revision(pd, cur_cfg)
    cur_paths = ["stage.json"] + [p for p in STAGE_ASSET_REL_PATHS if (pd / p).is_file()]
    res = restore_project_snapshot(
        pd,
        snapshot_id,
        current_tracked_paths=cur_paths,
        current_revision=cur_rev["revision"],
        current_hash=cur_rev["content_hash"],
    )
    new_cfg = load_stage_config(clean_id)
    new_rev = _sync_stage_revision(pd, new_cfg, force_bump=True)
    detail = get_project_detail(clean_id)
    detail["revision"] = new_rev["revision"]
    detail["restored_from"] = res["restored_from"]
    detail["backup_snapshot"] = res.get("backup_snapshot")
    return detail


def get_stage_review(pid: str) -> dict[str, Any]:
    clean_id = sanitize_id(pid)
    pd = project_dir(clean_id)
    if not (pd / "stage.json").is_file():
        raise FileNotFoundError(f"找不到地图工程 '{clean_id}'")
    return load_project_review(pd)


def update_stage_review(pid: str, patch: dict[str, Any]) -> dict[str, Any]:
    clean_id = sanitize_id(pid)
    pd = project_dir(clean_id)
    if not (pd / "stage.json").is_file():
        raise FileNotFoundError(f"找不到地图工程 '{clean_id}'")
    cur = load_project_review(pd)
    for k in ("status", "approved_items", "feedback_history", "last_agent_summary"):
        if k in patch:
            cur[k] = patch[k]
    if "add_feedback" in patch and isinstance(patch["add_feedback"], dict):
        fb = dict(patch["add_feedback"])
        fb.setdefault("created_at", _now_str())
        fb.setdefault("revision", _sync_stage_revision(pd)["revision"])
        cur.setdefault("feedback_history", []).append(fb)
        if fb.get("verdict") in ("approved", "needs_changes"):
            cur["status"] = fb["verdict"]
    return save_project_review(pd, cur)


def update_stage_config(pid: str, patch: dict[str, Any]) -> dict[str, Any]:
    clean_id = sanitize_id(pid)
    pd = project_dir(clean_id)
    base_revision = patch.get("base_revision")
    base_config = patch.get("base_config") if isinstance(patch.get("base_config"), dict) else None
    raw_cfg = patch.get("config") if isinstance(patch.get("config"), dict) else patch
    with project_write_lock(pd):
        cur = load_stage_config(clean_id)
        merged = dict(cur)
        for k in ("name", "name_en", "version", "author", "description", "description_en", "theme", "base_stage_id"):
            if k in raw_cfg:
                merged[k] = raw_cfg[k]
        for sec in ("visual", "audio", "rules"):
            if isinstance(raw_cfg.get(sec), dict):
                sub = dict(merged.get(sec) or {})
                sub.update(raw_cfg[sec])
                merged[sec] = sub
        if isinstance(raw_cfg.get("gimmicks"), list):
            merged["gimmicks"] = raw_cfg["gimmicks"]
        save_stage_config(clean_id, merged, base_revision=base_revision, base_config=base_config)
        return get_project_detail(clean_id)


# =============================================================================
# 2. Layer Import, Procedural Generation, Image Processing & Audio BGM
# =============================================================================
def _refresh_thumbnail(pd: Path) -> None:
    pb_p, pa_p = pd / "plane_b.png", pd / "plane_a.png"
    if not pb_p.is_file():
        return
    with Image.open(pb_p) as pb:
        pa = Image.open(pa_p) if pa_p.is_file() else None
        try:
            th = generate_thumbnail(pb, pa)
            th.save(pd / "thumbnail.png", format="PNG")
        finally:
            if pa is not None:
                pa.close()


def import_stage_layer(
    pid: str,
    layer: str,
    raw_bytes: bytes,
    *,
    auto_resize: bool = True,
    make_seamless: bool = False,
    strip_sky: str = "none",
) -> dict[str, Any]:
    clean_id = sanitize_id(pid)
    pd = project_dir(clean_id)
    if not (pd / "stage.json").is_file():
        raise FileNotFoundError(f"找不到地图工程 '{clean_id}'")
    if layer not in ("plane_b", "plane_a", "overlay", "thumbnail"):
        raise ValueError(f"不支持的图层名: {layer}")

    img = Image.open(io.BytesIO(raw_bytes))
    if layer == "plane_b":
        img = img.convert("RGB")
        if auto_resize and img.size != (STAGE_W, STAGE_H):
            img = img.resize((STAGE_W, STAGE_H), Image.Resampling.LANCZOS)
        if make_seamless:
            img = make_seamless_horizontal(img)
        img.save(pd / "plane_b.png", format="PNG")
    elif layer == "plane_a":
        img = img.convert("RGBA")
        if auto_resize and img.size != (STAGE_W, STAGE_H):
            img = img.resize((STAGE_W, STAGE_H), Image.Resampling.LANCZOS)
        if strip_sky and strip_sky != "none":
            img = strip_sky_background(img, mode=strip_sky)
        if make_seamless:
            img = make_seamless_horizontal(img)
        img.save(pd / "plane_a.png", format="PNG")
    elif layer == "overlay":
        img = img.convert("RGBA")
        if auto_resize:
            # Support BOTH 2048x1024 seamless world-scrolling foreground AND 1280x768 viewport foreground!
            if img.size not in ((STAGE_W, STAGE_H), (1280, 768)):
                target_sz = (STAGE_W, STAGE_H) if (img.width >= 1600 or (img.width / max(1, img.height)) >= 1.85) else (1280, 768)
                img = img.resize(target_sz, Image.Resampling.LANCZOS)
        if strip_sky and strip_sky != "none":
            img = strip_sky_background(img, mode=strip_sky)
        if make_seamless:
            img = make_seamless_horizontal(img)
        img.save(pd / "overlay.png", format="PNG")
    elif layer == "thumbnail":
        img = img.convert("RGB").resize((320, 180), Image.Resampling.LANCZOS)
        img.save(pd / "thumbnail.png", format="PNG")

    if layer in ("plane_b", "plane_a"):
        _refresh_thumbnail(pd)
    _sync_stage_revision(pd)
    return get_project_detail(clean_id)


def delete_stage_layer(pid: str, layer: str) -> dict[str, Any]:
    clean_id = sanitize_id(pid)
    pd = project_dir(clean_id)
    if layer not in ("overlay",):
        raise ValueError("仅可选图层 (overlay) 支持直接删除")
    target = pd / f"{layer}.png"
    target.unlink(missing_ok=True)
    _sync_stage_revision(pd)
    return get_project_detail(clean_id)


def process_stage_layer(
    pid: str,
    layer: str,
    op: str,
    *,
    blend_px: int = 96,
    sky_mode: str = "auto",
    tolerance: int = 38,
    brightness: float = 1.0,
    contrast: float = 1.0,
    saturation: float = 1.0,
    tint: tuple[float, float, float] = (1.0, 1.0, 1.0),
) -> dict[str, Any]:
    clean_id = sanitize_id(pid)
    pd = project_dir(clean_id)
    if layer not in ("plane_b", "plane_a", "overlay"):
        raise ValueError("仅支持处理 plane_b、plane_a 或 overlay")
    fp = pd / f"{layer}.png"
    if not fp.is_file():
        raise FileNotFoundError(f"图层 {layer}.png 不存在")

    with Image.open(fp) as im:
        img = im.convert("RGB" if layer == "plane_b" else "RGBA")

    if op == "seamless":
        img = make_seamless_horizontal(img, blend_px=blend_px)
    elif op == "strip_sky":
        if layer not in ("plane_a", "overlay"):
            raise ValueError("抠除天空透明通道仅适用于前景层 plane_a 或 overlay")
        img = strip_sky_background(img, mode=sky_mode, tolerance=tolerance)
    elif op == "grade":
        img = grade_stage_image(img, brightness=brightness, contrast=contrast, saturation=saturation, tint=tint)
    elif op == "resize_2048":
        img = img.resize((STAGE_W, STAGE_H), Image.Resampling.LANCZOS)
    else:
        raise ValueError(f"未知的图像处理操作: {op}")

    _save_pil_png_atomic(img, fp)
    _refresh_thumbnail(pd)
    _sync_stage_revision(pd)
    return get_project_detail(clean_id)


def generate_theme_into_project(
    pid: str,
    theme_id: str,
    *,
    apply_visual: bool = True,
    apply_rules_and_gimmicks: bool = True,
) -> dict[str, Any]:
    clean_id = sanitize_id(pid)
    pd = project_dir(clean_id)
    cfg = load_stage_config(clean_id)
    eff_theme = theme_id if theme_id in STAGE_THEME_MAP else "volcanic_caldera"
    t = STAGE_THEME_MAP[eff_theme]

    pb, pa, th = generate_procedural_stage(eff_theme)
    pb.save(pd / "plane_b.png", format="PNG")
    pa.save(pd / "plane_a.png", format="PNG")
    th.save(pd / "thumbnail.png", format="PNG")

    cfg["theme"] = eff_theme
    cfg["base_stage_id"] = int(t["base_stage_id"])
    if apply_visual:
        cfg["visual"] = dict(t["visual"])
    if apply_rules_and_gimmicks:
        cfg["rules"] = dict(t["rules"])
        cfg["gimmicks"] = [dict(g) for g in t["gimmicks"]]
    save_stage_config(clean_id, cfg)
    return get_project_detail(clean_id)


def get_layer_png_bytes(pid: str, layer: str) -> bytes:
    clean_id = sanitize_id(pid)
    pd = project_dir(clean_id)
    if layer not in ("plane_b", "plane_a", "overlay", "thumbnail"):
        raise ValueError("非法图层名")
    fp = pd / f"{layer}.png"
    if not fp.is_file():
        raise FileNotFoundError(f"找不到 {layer}.png")
    return fp.read_bytes()


def get_safe_zone_blueprint_png() -> bytes:
    im = render_safe_zone_blueprint(STAGE_W, STAGE_H)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def _encode_pcm16_stereo_wav(stereo_f32: np.ndarray, src_rate: int, dst_rate: int = 44100) -> bytes:
    """Resample (N, 2) float32 [-1..1] audio to 44.1kHz stereo 16-bit PCM WAV using pure numpy + stdlib wave."""
    if stereo_f32.ndim == 1:
        stereo_f32 = np.stack([stereo_f32, stereo_f32], axis=1)
    elif stereo_f32.shape[1] == 1:
        stereo_f32 = np.repeat(stereo_f32, 2, axis=1)
    elif stereo_f32.shape[1] > 2:
        stereo_f32 = stereo_f32[:, :2]
    n_src = int(stereo_f32.shape[0])
    if n_src < 16:
        raise ValueError("音频长度过短")
    if src_rate != dst_rate and src_rate > 0:
        n_dst = max(16, int(round(n_src * float(dst_rate) / float(src_rate))))
        xp = np.linspace(0.0, float(n_src - 1), n_src, dtype=np.float64)
        xq = np.linspace(0.0, float(n_src - 1), n_dst, dtype=np.float64)
        l_ch = np.interp(xq, xp, stereo_f32[:, 0].astype(np.float64))
        r_ch = np.interp(xq, xp, stereo_f32[:, 1].astype(np.float64))
        stereo_f32 = np.stack([l_ch, r_ch], axis=1)
    pcm16 = np.clip(np.round(stereo_f32 * 32767.0), -32768, 32767).astype("<i2")
    out = io.BytesIO()
    with wave.open(out, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(dst_rate)
        wf.writeframes(pcm16.tobytes())
    return out.getvalue()


def _normalize_wav_pure_python(raw_bytes: bytes) -> bytes | None:
    """Decode standard RIFF/WAVE (PCM 8/16/24/32-bit, IEEE Float 32-bit, WAVE_FORMAT_EXTENSIBLE, any rate/channels)
    into clean 44.1kHz 16-bit stereo PCM WAV with ZERO external binaries."""
    if len(raw_bytes) < 44 or raw_bytes[:4] != b"RIFF" or raw_bytes[8:12] != b"WAVE":
        return None
    audio_fmt = 0
    nch = 0
    srate = 0
    bps = 0
    data_chunk: bytes | None = None
    pos = 12
    n = len(raw_bytes)
    while pos + 8 <= n:
        cid = raw_bytes[pos : pos + 4]
        csz = int.from_bytes(raw_bytes[pos + 4 : pos + 8], "little")
        end = min(n, pos + 8 + csz)
        payload = raw_bytes[pos + 8 : end]
        if cid == b"fmt " and len(payload) >= 16:
            audio_fmt = int.from_bytes(payload[0:2], "little")
            nch = int.from_bytes(payload[2:4], "little")
            srate = int.from_bytes(payload[4:8], "little")
            bps = int.from_bytes(payload[14:16], "little")
            if audio_fmt == 0xFFFE and len(payload) >= 40:
                audio_fmt = int.from_bytes(payload[24:26], "little")
        elif cid == b"data":
            data_chunk = payload
        pos += 8 + csz + (csz & 1)

    if data_chunk is None or nch < 1 or srate < 8000 or srate > 192000:
        return None
    # Fast-path: already exact 44.1kHz 16-bit stereo PCM WAV
    if audio_fmt == 1 and bps == 16 and nch == 2 and srate == 44100:
        # Rebuild minimal clean 44-byte header (strips trailing junk/LIST chunks that some players dislike)
        out = io.BytesIO()
        with wave.open(out, "wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(44100)
            wf.writeframes(data_chunk[: (len(data_chunk) // 4) * 4])
        return out.getvalue()

    frame_bytes = nch * (bps // 8)
    if frame_bytes <= 0 or len(data_chunk) < frame_bytes * 16:
        return None
    usable = (len(data_chunk) // frame_bytes) * frame_bytes
    raw_d = data_chunk[:usable]

    if audio_fmt == 1 and bps == 8:
        arr = (np.frombuffer(raw_d, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif audio_fmt == 1 and bps == 16:
        arr = np.frombuffer(raw_d, dtype="<i2").astype(np.float32) / 32768.0
    elif audio_fmt == 1 and bps == 24:
        b = np.frombuffer(raw_d, dtype=np.uint8).reshape(-1, 3)
        v = b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8) | (b[:, 2].astype(np.int32) << 16)
        v = np.where(v >= 0x800000, v - 0x1000000, v)
        arr = v.astype(np.float32) / 8388608.0
    elif audio_fmt == 1 and bps == 32:
        arr = np.frombuffer(raw_d, dtype="<i4").astype(np.float32) / 2147483648.0
    elif audio_fmt == 3 and bps == 32:
        arr = np.frombuffer(raw_d, dtype="<f4").astype(np.float32)
    else:
        return None

    return _encode_pcm16_stereo_wav(arr.reshape(-1, nch), srate, 44100)


def _find_ffmpeg_exe() -> str | None:
    if _pr_find_ffmpeg is not None:
        return _pr_find_ffmpeg(REPO_DIR)
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    exe_name = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
    for cand in (
        REPO_DIR / "runtime" / exe_name,
        REPO_DIR / "tools" / exe_name,
        REPO_DIR / "bin" / exe_name,
    ):
        if cand.is_file():
            return str(cand)
    try:
        import imageio_ffmpeg  # type: ignore

        ff = imageio_ffmpeg.get_ffmpeg_exe()
        if ff and Path(ff).is_file():
            return str(ff)
    except Exception:
        pass
    return None


def import_bgm_wav(pid: str, wav_bytes: bytes, filename: str = "bgm.wav", bgm_mode: str = "mix") -> dict[str, Any]:
    clean_id = sanitize_id(pid)
    pd = project_dir(clean_id)
    cfg = load_stage_config(clean_id)
    if len(wav_bytes) < 44 or len(wav_bytes) > 96 * 1024 * 1024:
        raise ValueError("音频文件大小须在 44 B ~ 96 MB 之间")

    # 1. Pure-Python zero-dependency WAV normalization (8/16/24/32-bit PCM & 32-bit Float, any sample rate/channels)
    final_wav = _normalize_wav_pure_python(wav_bytes)

    # 2. Compressed formats (MP3/OGG/FLAC/M4A) uploaded via direct API/CLI: try soundfile or ffmpeg/imageio-ffmpeg
    if final_wav is None:
        try:
            import soundfile as sf  # type: ignore

            data_sf, sr_sf = sf.read(io.BytesIO(wav_bytes), dtype="float32", always_2d=True)
            final_wav = _encode_pcm16_stereo_wav(data_sf, int(sr_sf), 44100)
        except Exception:
            final_wav = None

    if final_wav is None:
        ffmpeg_exe = _find_ffmpeg_exe()
        if not ffmpeg_exe:
            raise ValueError(
                "当前环境未检测到 ffmpeg，服务端无法直接转码该压缩音频（MP3/OGG/FLAC）。"
                "请在地图工坊网页端重新上传（已内置浏览器零依赖自动解码），或先转为 WAV 后再通过 API 上传。"
            )
        with tempfile.TemporaryDirectory(prefix="yyh_bgm_conv_") as td:
            src_ext = Path(filename).suffix or ".audio"
            src_p = Path(td) / f"in{src_ext}"
            dst_p = Path(td) / "out.wav"
            src_p.write_bytes(wav_bytes)
            try:
                r = subprocess.run(
                    [
                        ffmpeg_exe, "-y", "-loglevel", "error",
                        "-i", str(src_p),
                        "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le",
                        str(dst_p),
                    ],
                    capture_output=True, text=True, timeout=60,
                )
            except OSError as exc:
                raise ValueError(f"调用 ffmpeg 失败（{exc}），请通过地图工坊网页端上传或转为 WAV 格式") from exc
            if r.returncode != 0 or not dst_p.is_file():
                raise ValueError(f"无法解码音频文件（请上传 WAV/MP3/OGG/FLAC，ffmpeg 错误: {r.stderr.strip()[:200]}）")
            final_wav = dst_p.read_bytes()

    if len(final_wav) > 96 * 1024 * 1024:
        raise ValueError("解码后的 44.1kHz 立体声 WAV 超过 96 MB 上限（约 9.5 分钟），请裁剪曲目长度后再上传")

    atomic_write_bytes(pd / "bgm.wav", final_wav)
    cfg["audio"]["bgm_filename"] = Path(filename).name[:64]
    if cfg["audio"]["bgm_mode"] == "vanilla":
        cfg["audio"]["bgm_mode"] = bgm_mode if bgm_mode in ("mix", "override") else "mix"
    if cfg["audio"]["bgm_mode"] == "mix" and float(cfg["audio"].get("core_audio_mix", 0.45)) < 0.70:
        # SMPS-68K automatically silences ONLY vanilla BGM, so keep crisp punch/Spirit Gun/voice SFX at 0.95!
        cfg["audio"]["core_audio_mix"] = 0.95
    save_stage_config(clean_id, cfg)
    return get_project_detail(clean_id)


def generate_bgm_into_project(pid: str, theme_id: str | None = None, duration_sec: float = 8.0) -> dict[str, Any]:
    clean_id = sanitize_id(pid)
    cfg = load_stage_config(clean_id)
    eff_theme = theme_id or cfg.get("theme") or "volcanic_caldera"
    wav_raw = generate_theme_bgm_wav(eff_theme, duration_sec=max(4.0, min(20.0, float(duration_sec))))
    return import_bgm_wav(clean_id, wav_raw, filename=f"{eff_theme}_loop.wav", bgm_mode="mix")


def delete_bgm_wav(pid: str) -> dict[str, Any]:
    clean_id = sanitize_id(pid)
    pd = project_dir(clean_id)
    cfg = load_stage_config(clean_id)
    (pd / "bgm.wav").unlink(missing_ok=True)
    cfg["audio"]["bgm_mode"] = "vanilla"
    cfg["audio"]["bgm_filename"] = ""
    save_stage_config(clean_id, cfg)
    return get_project_detail(clean_id)


def get_bgm_wav_bytes(pid: str) -> bytes:
    fp = project_dir(pid) / "bgm.wav"
    if not fp.is_file():
        raise FileNotFoundError("当前工程尚未配置自定义 bgm.wav")
    return fp.read_bytes()


# =============================================================================
# 3. 5-Dimension Quality Audit (0..100 Score, S/A/B/C Grade)
# =============================================================================
def audit_project(pid: str) -> dict[str, Any]:
    clean_id = sanitize_id(pid)
    pd = project_dir(clean_id)
    cfg = load_stage_config(clean_id)

    checks: list[dict[str, Any]] = []
    total = 0

    # Dim 1: Dual-plane presence, 2048x1024 resolution & seamless wrap continuity (25 pts)
    pb_p, pa_p = pd / "plane_b.png", pd / "plane_a.png"
    d1 = 0
    d1_notes: list[str] = []
    if pb_p.is_file() and pa_p.is_file():
        with Image.open(pb_p) as pb, Image.open(pa_p) as pa:
            d1 += 10
            if pb.size == (STAGE_W, STAGE_H) and pa.size == (STAGE_W, STAGE_H):
                d1 += 8
            else:
                d1_notes.append(f"建议 2048x1024（当前 B={pb.size}, A={pa.size}）")
            seam_b = measure_horizontal_seam_delta(pb)
            if seam_b <= 14.0:
                d1 += 7
            elif seam_b <= 32.0:
                d1 += 4
                d1_notes.append(f"远景左右接缝色差 {seam_b:.1f}，建议执行「水平无缝融合」")
            else:
                d1_notes.append(f"远景左右接缝较明显 ({seam_b:.1f})，请点「水平无缝融合」")
    else:
        d1_notes.append("缺少 plane_b.png 或 plane_a.png 双层舞台底图")
    checks.append({"key": "resolution_seamless", "title": "双层分辨率与无缝衔接", "score": d1, "max": 25, "ok": d1 >= 20, "notes": d1_notes})
    total += d1

    # Dim 2: Plane A sky transparency & floor coverage (20 pts)
    d2 = 0
    d2_notes: list[str] = []
    if pa_p.is_file():
        with Image.open(pa_p) as pa_im:
            arr = np.array(pa_im.convert("RGBA"), dtype=np.uint8)
            sky_alpha = float(np.mean(arr[: int(arr.shape[0] * 0.55), :, 3] < 24))
            floor_alpha = float(np.mean(arr[int(arr.shape[0] * 0.72) :, :, 3] > 200))
            if sky_alpha >= 0.45:
                d2 += 12
            elif sky_alpha >= 0.15:
                d2 += 7
                d2_notes.append(f"前景上半区透明率仅 {sky_alpha*100:.0f}%，可能遮挡远景天空")
            else:
                d2_notes.append("前景层未抠出天空透明区，建议点击「一键抠除天空」")
            if floor_alpha >= 0.65:
                d2 += 8
            elif floor_alpha >= 0.20:
                d2 += 5
                d2_notes.append("战斗地面区域实色覆盖偏低，角色站立感可能略飘")
            else:
                d2_notes.append("前景地面几乎全透明（若由远景承载地面则可忽略）")
    else:
        d2_notes.append("缺少 plane_a.png")
    checks.append({"key": "alpha_cutout", "title": "前景抠图与视差透空", "score": d2, "max": 20, "ok": d2 >= 15, "notes": d2_notes})
    total += d2

    # Dim 3: Visual readability & HUD safety (15 pts)
    d3 = 15
    d3_notes: list[str] = []
    vis = cfg["visual"]
    if vis["brightness"] < 0.45 or vis["brightness"] > 1.65:
        d3 -= 5
        d3_notes.append("亮度参数过于极端，可能影响人物剪影辨识度")
    if vis["fog_strength"] > 0.65:
        d3 -= 4
        d3_notes.append("雾效浓度过高，建议 ≤ 0.50 以免遮挡技能判定")
    checks.append({"key": "readability", "title": "战斗可读性与光影平衡", "score": max(0, d3), "max": 15, "ok": d3 >= 12, "notes": d3_notes})
    total += max(0, d3)

    # Dim 4: Arena rules & terrain gimmicks balance (20 pts)
    d4 = 20
    d4_notes: list[str] = []
    rul = cfg["rules"]
    if rul["arena_right_pct"] - rul["arena_left_pct"] < 0.35:
        d4 -= 6
        d4_notes.append("铁笼边界过窄，容易导致双方出生重叠或无法拉扯")
    if rul["hp_regen"] < -8.0 and rul["hp_regen_lethal"]:
        d4 -= 5
        d4_notes.append("全域致死掉血过快，建议降低速率或关闭致死开关")
    active_gims = [g for g in cfg["gimmicks"] if g.get("enabled", True)]
    for g in active_gims:
        if g["x_max"] - g["x_min"] > 0.75 and g["type"] in ("hazard_burn", "lightning_strike"):
            d4 -= 4
            d4_notes.append(f"机关「{g['name']}」覆盖超过 75% 场地，缺少安全站位")
            break
    checks.append({"key": "gameplay_balance", "title": "地形机关与物理规则平衡", "score": max(0, d4), "max": 20, "ok": d4 >= 15, "notes": d4_notes})
    total += max(0, d4)

    # Dim 5: Zero-ROM compliance & package metadata (20 pts)
    d5 = 0
    d5_notes: list[str] = []
    if cfg.get("name") and cfg.get("author"):
        d5 += 6
    if (pd / "thumbnail.png").is_file():
        d5 += 6
    else:
        d5_notes.append("缺少 thumbnail.png 预览缩略图")
    # Ensure bad_files never includes hidden studio metadata or playtest shots
    bad_files = [
        f.name for f in pd.iterdir()
        if f.is_file()
        and not f.name.startswith(".")
        and (f.suffix.lower() in FORBIDDEN_EXTS or f.suffix.lower() in ROM_FORBIDDEN_EXTS or (f.suffix.lower() == ".md" and f.name.lower() != "readme.md"))
    ]
    if not bad_files:
        d5 += 8
    else:
        d5_notes.append(f"发现违禁/ROM 文件: {', '.join(bad_files)}")
    checks.append({"key": "compliance_meta", "title": "零 ROM 合规与包完整性", "score": d5, "max": 20, "ok": d5 >= 16, "notes": d5_notes})
    total += d5

    grade = "S" if total >= 90 else ("A" if total >= 80 else ("B" if total >= 65 else "C"))
    audio_mode = str((cfg.get("audio") or {}).get("bgm_mode") or "vanilla").lower()
    has_custom_bgm = (pd / "bgm.wav").is_file() and audio_mode != "vanilla"
    return {
        "ok": total >= 70 and not bad_files and pb_p.is_file() and pa_p.is_file(),
        "score": total,
        "grade": grade,
        "checks": checks,
        "visual_checks": {
            "seam": {"ok": d1 >= 20, "score": d1, "max": 25, "notes": d1_notes},
            "footing": {"ok": d2 >= 15, "score": d2, "max": 20, "notes": d2_notes},
            "occlusion": {"ok": d2 >= 15, "notes": d2_notes},
            "readability": {"ok": d3 >= 12, "score": max(0, d3), "max": 15, "notes": d3_notes},
        },
        "gimmick_count": len(active_gims),
        "gimmick_status": "not_applicable" if len(active_gims) == 0 else "pending_runtime",
        "audio_review": "pending_human_listen" if has_custom_bgm else "not_applicable",
    }


def evaluate_stage_verification(
    cfg: dict[str, Any],
    verify_data: dict[str, Any] | None,
    *,
    per_gimmick_results: list[dict[str, Any]] | None = None,
    audit_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Honest Stage Studio runtime & visual verification evaluator (STAGE01).

    - Always retains footing, seam, occlusion, and readability checks for ALL stages.
    - 0 enabled gimmicks -> `gimmick_verification.status == "not_applicable"` (ok=True).
    - >1 enabled gimmicks with only aggregate `total_triggers` -> `status == "inconclusive"` (ok=False),
      because total_triggers cannot prove every individual gimmick triggered!
    - Custom BGM stays `"pending_human_listen"` (never auto-marked audio pass).
    """
    cs = (verify_data or {}).get("custom_stage") or {}
    enabled_gims = [g for g in (cfg.get("gimmicks") or []) if g.get("enabled", True)]
    n_enabled = len(enabled_gims)
    total_triggers = int(cs.get("triggers", 0) or 0)
    tex_ok = bool(cs.get("active") and cs.get("tex_b") and cs.get("tex_a")) if cs else False

    visual_checks = (audit_data or {}).get("visual_checks") or {
        "seam": {"ok": True},
        "footing": {"ok": True},
        "occlusion": {"ok": True},
        "readability": {"ok": True},
    }
    visual_checks = {
        **visual_checks,
        "textures_loaded": {
            "ok": tex_ok,
            "active": bool(cs.get("active")),
            "tex_b": bool(cs.get("tex_b")),
            "tex_a": bool(cs.get("tex_a")),
        },
    }

    if n_enabled == 0:
        gim_ver = {
            "status": "not_applicable",
            "ok": True,
            "enabled_count": 0,
            "total_triggers": total_triggers,
            "per_gimmick": [],
            "reason": "纯视觉舞台（无启用地形机关），机关验证项标记为 not_applicable",
        }
    elif n_enabled == 1:
        g0 = enabled_gims[0]
        g_ok = total_triggers > 0
        gim_ver = {
            "status": "pass" if g_ok else "fail",
            "ok": g_ok,
            "enabled_count": 1,
            "total_triggers": total_triggers,
            "per_gimmick": [{"name": g0.get("name"), "type": g0.get("type"), "triggers": total_triggers, "passed": g_ok}],
            "reason": "" if g_ok else f"启用的机关「{g0.get('name')}」实机触发次数为 0",
        }
    else:
        if per_gimmick_results is not None and len(per_gimmick_results) == n_enabled:
            all_ok = all(bool(r.get("passed")) for r in per_gimmick_results)
            confirmed_fails = [str(r.get("name") or r.get("type")) for r in per_gimmick_results if r.get("status") == "fail"]
            not_reached = [str(r.get("name") or r.get("type")) for r in per_gimmick_results if r.get("status") == "not_reached"]
            if all_ok:
                g_status = "pass"
                g_reason = ""
            elif confirmed_fails:
                g_status = "fail"
                g_reason = f"已证实失效：{', '.join(confirmed_fails)}" + (f"；另 {len(not_reached)} 项未证实进入触发区：{', '.join(not_reached)}" if not_reached else "")
            elif not_reached:
                g_status = "not_reached"
                g_reason = f"触发条件未证实满足（未证实进入触发区/线位，不足以判定失效）：{', '.join(not_reached)}"
            else:
                failed_names = [str(r.get("name") or r.get("type")) for r in per_gimmick_results if not r.get("passed")]
                g_status = "fail"
                g_reason = f"以下机关单独验证未触发：{', '.join(failed_names)}"
            gim_ver = {
                "status": g_status,
                "ok": all_ok,
                "enabled_count": n_enabled,
                "passed_count": sum(1 for r in per_gimmick_results if r.get("passed")),
                "not_reached_count": len(not_reached),
                "failed_count": len(confirmed_fails),
                "total_triggers": total_triggers,
                "per_gimmick": per_gimmick_results,
                "reason": g_reason,
            }
        else:
            pending_gims = [
                {
                    "index": idx_g,
                    "name": g.get("name") or f"机关 #{idx_g + 1}",
                    "type": g.get("type") or "",
                    "x_min": g.get("x_min"),
                    "x_max": g.get("x_max"),
                    "status": "inconclusive",
                    "passed": False,
                }
                for idx_g, g in enumerate(enabled_gims)
            ]
            gim_ver = {
                "status": "inconclusive",
                "ok": False,
                "enabled_count": n_enabled,
                "total_triggers": total_triggers,
                "per_gimmick": [],
                "pending_gimmicks": pending_gims,
                "can_retest_individually": True,
                "reason": (
                    f"启用了 {n_enabled} 个机关，合计触发 {total_triggers} 次；"
                    "总计数不能证明全部机关均有效（有触发，单项未确认），请点击「逐个复测」做隔离验证。"
                ),
            }

    aud_cfg = cfg.get("audio") or {}
    audio_review = (
        "pending_human_listen"
        if str(aud_cfg.get("bgm_mode") or "vanilla").lower() != "vanilla" and bool(aud_cfg.get("bgm_filename"))
        else "not_applicable"
    )
    overall_ok = bool(tex_ok and gim_ver["ok"])
    return {
        "ok": overall_ok,
        "visual_checks": visual_checks,
        "gimmick_verification": gim_ver,
        "audio_review": audio_review,
    }


# =============================================================================
# 4. .yyhstage Export / Import / Launcher Install / Community Feed
# =============================================================================
def export_yyhstage_bytes(pid: str) -> tuple[bytes, dict[str, Any]]:
    """Build a 100% copyright-free, compliant `.yyhstage` ZIP package in memory."""
    clean_id = sanitize_id(pid)
    pd = project_dir(clean_id)
    cfg = load_stage_config(clean_id)
    pb_p, pa_p = pd / "plane_b.png", pd / "plane_a.png"
    if not pb_p.is_file() or not pa_p.is_file():
        raise ValueError("导出失败：缺少 plane_b.png 或 plane_a.png")
    if not (pd / "thumbnail.png").is_file():
        _refresh_thumbnail(pd)

    buf = io.BytesIO()
    included: list[str] = []
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.writestr("stage.json", json.dumps(cfg, ensure_ascii=False, indent=2).encode("utf-8"))
        included.append("stage.json")
        for fname in ("plane_b.png", "plane_a.png", "overlay.png", "thumbnail.png", "bgm.wav"):
            fp = pd / fname
            if fp.is_file():
                zf.write(fp, fname)
                included.append(fname)
        readme = (
            f"YYH Stage Mod: {cfg['name']} ({cfg['id']}) v{cfg['version']}\n"
            f"Author: {cfg['author']}\n"
            f"Created with YYH Stage Studio v{__version__} (0 copyrighted ROM bytes)\n"
            f"Install: Drop into stage_mods/ or import via Launcher -> Mods Hub.\n"
        )
        zf.writestr("README.txt", readme.encode("utf-8"))
        included.append("README.txt")

    raw = buf.getvalue()
    return raw, {
        "ok": True,
        "id": cfg["id"],
        "name": cfg["name"],
        "version": cfg["version"],
        "filename": f"{cfg['id']}.yyhstage",
        "files": included,
        "size_bytes": len(raw),
        "size_kb": round(len(raw) / 1024.0, 1),
        "md5": hashlib.md5(raw).hexdigest(),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }


def import_yyhstage_bytes(
    raw_bytes: bytes,
    *,
    new_project_id: str | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Safely validate & unpack a `.yyhstage` archive into an editable Stage Studio project."""
    with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
        members = [m for m in zf.infolist() if m.filename and not m.filename.startswith("__MACOSX/")]
        if not members:
            raise ValueError("压缩包为空")
        stage_json_member: zipfile.ZipInfo | None = None
        prefix = ""
        for m in members:
            raw_n = m.filename.replace("\\", "/")
            if raw_n.startswith("/") or (len(raw_n) >= 2 and raw_n[1] == ":"):
                raise ValueError(f"安全拦截：非法绝对路径 ({m.filename})")
            parts = [seg for seg in raw_n.split("/") if seg and seg != "."]
            if any(seg == ".." for seg in parts):
                raise ValueError(f"安全拦截：路径穿越 ({m.filename})")
            if m.is_dir() or not parts:
                continue
            fl = parts[-1].lower()
            ext = Path(fl).suffix.lower()
            if ext in FORBIDDEN_EXTS:
                raise ValueError(f"安全拦截：禁止可执行文件 ({m.filename})")
            if ext in ROM_FORBIDDEN_EXTS or (ext == ".md" and fl != "readme.md"):
                raise ValueError(f"合规拦截：严禁包含 ROM 文件 ({m.filename})")
            if fl == "stage.json" and len(parts) <= 2:
                stage_json_member = m
                prefix = (parts[0] + "/") if len(parts) == 2 else ""

        if stage_json_member is None:
            raise ValueError("无效的 .yyhstage 地图模组：缺少 stage.json")

        cfg_raw = json.loads(zf.read(stage_json_member).decode("utf-8"))
        pid = sanitize_id(new_project_id or cfg_raw.get("id") or "imported_stage")
        pd = project_dir(pid)
        if pd.exists() and not overwrite:
            raise FileExistsError(f"工程 '{pid}' 已存在（请更换工程 ID 或勾选覆盖）")
        if pd.exists():
            shutil.rmtree(pd, ignore_errors=True)
        pd.mkdir(parents=True, exist_ok=True)

        allowed_files = {"plane_b.png", "plane_a.png", "overlay.png", "thumbnail.png", "bgm.wav"}
        for m in members:
            if m.is_dir():
                continue
            rn = m.filename.replace("\\", "/")
            if prefix and not rn.startswith(prefix):
                continue
            rel = rn[len(prefix):] if prefix else rn
            if "/" not in rel and rel.lower() in allowed_files:
                (pd / rel.lower()).write_bytes(zf.read(m))

        cfg_raw["id"] = pid
        save_stage_config(pid, cfg_raw)
        if not (pd / "thumbnail.png").is_file() and (pd / "plane_b.png").is_file():
            _refresh_thumbnail(pd)
        return get_project_detail(pid)


def install_project_to_launcher(
    pid: str,
    *,
    enable: bool = True,
    select_in_launcher: bool = False,
) -> dict[str, Any]:
    """Export `.yyhstage` directly into `stage_mods/<id>.yyhstage` with atomic write & SHA-256 readback."""
    raw, rep = export_yyhstage_bytes(pid)
    mods_dir = get_stage_mods_dir()
    mods_dir.mkdir(parents=True, exist_ok=True)
    dst = mods_dir / f"{rep['id']}.yyhstage"
    atomic_write_bytes(dst, raw)
    actual_sha = hashlib.sha256(dst.read_bytes()).hexdigest()
    if actual_sha != rep["sha256"]:
        raise RuntimeError(f"安装校验失败：SHA-256 不一致 ({actual_sha} != {rep['sha256']})")

    rep["installed"] = True
    rep["installed_path"] = str(dst.resolve())
    rep["verified_sha256"] = actual_sha
    rep["activated"] = False
    rep["status"] = "installed"

    settings_path = get_user_settings_path()
    if enable or select_in_launcher:
        settings: dict[str, Any] = {}
        if settings_path.is_file():
            try:
                settings = json.loads(settings_path.read_text(encoding="utf-8"))
            except Exception:
                settings = {}
        if enable:
            dis = [str(x) for x in settings.get("disabled_stage_mods", []) if str(x) != rep["id"]]
            settings["disabled_stage_mods"] = dis
        if select_in_launcher:
            settings["stage"] = f"stage_mod:{rep['id']}"
        try:
            _write_user_settings_atomic(settings_path, settings)
            rep["activated"] = bool(select_in_launcher)
            rep["enabled_in_launcher"] = bool(enable)
            rep["selected_in_launcher"] = bool(select_in_launcher)
        except Exception as exc:
            rep["activated"] = False
            rep["enabled_in_launcher"] = False
            rep["selected_in_launcher"] = False
            rep["status"] = "copied_not_activated"
            rep["activation_error"] = str(exc)
    else:
        rep["enabled_in_launcher"] = False
        rep["selected_in_launcher"] = False
    return rep


def generate_feed_entry(pid: str, download_url: str = "") -> dict[str, Any]:
    raw, rep = export_yyhstage_bytes(pid)
    cfg = load_stage_config(pid)
    entry = {
        "id": cfg["id"],
        "name": cfg["name"],
        "version": cfg["version"],
        "author": cfg["author"],
        "type": "stage_mod",
        "category": "Stage Mod",
        "summary": cfg.get("description") or f"Custom HD-2D Arena ({len(cfg['gimmicks'])} gimmicks)",
        "filename": rep["filename"],
        "size_bytes": rep["size_bytes"],
        "md5": rep["md5"],
        "sha256": rep["sha256"],
        "download_url": download_url or f"https://example.com/mods/{rep['filename']}",
    }
    return {
        "ok": True,
        "feed": {
            "source_name": f"{cfg['author']} Stage Mods",
            "mods": [entry],
        },
        "entry": entry,
    }


# =============================================================================
# 5. Live Interactive & Headless OpenGL 3.3 Playtest (`yyh_hd.dll`)
# =============================================================================
def _get_enabled_hd_pack_dirs() -> list[Path]:
    out: list[Path] = []
    if not HD_PACKS_DIR.is_dir():
        return out
    try:
        settings = json.loads(USER_SETTINGS_PATH.read_text(encoding="utf-8")) if USER_SETTINGS_PATH.is_file() else {}
    except Exception:
        settings = {}
    en = settings.get("enabled_hd_packs")
    order = [str(x) for x in (settings.get("hd_pack_order") or [])]
    en_set = {str(x) for x in en} if isinstance(en, list) else None
    candidates = [p for p in HD_PACKS_DIR.iterdir() if p.is_dir() and not p.name.startswith((".", "_"))]
    if order:
        rank = {k: i for i, k in enumerate(order)}
        candidates.sort(key=lambda p: (rank.get(p.name, 9999), p.name.lower()))
    else:
        candidates.sort(key=lambda p: p.name.lower())
    for d in candidates:
        if en_set is not None and d.name not in en_set:
            continue
        if (d / "pack.json").is_file() or (d / "fighters").is_dir():
            out.append(d.resolve())
    return out


def _make_dll_runner_script(cli_args: list[str]) -> str:
    enc_list = ", ".join(f"{a!r}.encode('utf-8')" for a in cli_args)
    return (
        "import ctypes, os, sys; "
        f"os.add_dll_directory(r'{HD_DLL.parent}') if hasattr(os, 'add_dll_directory') else None; "
        f"lib = ctypes.CDLL(r'{HD_DLL}'); "
        "lib.yyh_hd_run_cli.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_char_p)]; "
        "lib.yyh_hd_run_cli.restype = ctypes.c_int; "
        f"args = [{enc_list}]; "
        "arr = (ctypes.c_char_p * len(args))(*args); "
        "sys.exit(lib.yyh_hd_run_cli(len(args), arr))"
    )


def _build_stage_test_inputs(
    walk_to_center: bool = True,
    total_frames: int = 360,
    *,
    target_x_norm: float | None = None,
    target_lane: str = "both",
    add_jump: bool = True,
) -> bytes:
    """2-port retro pad stream that waits past intro (~300f) then walks fighters toward the target arena zone & lane!"""
    # Exact Genesis Plus GX libretro pad bits: Up=4, Left=6, Right=7, MD_C(JOYPAD_A)=8, MD_X(JOYPAD_L)=10
    R, L, U, C, X = 1 << 7, 1 << 6, 1 << 4, 1 << 8, 1 << 10
    n = max(120, int(total_frames))
    want_back = str(target_lane or "both").strip().lower() == "back"
    buf = bytearray()
    for f in range(n):
        m1, m2 = 0, 0
        if f >= 302:
            if want_back and 306 <= f <= 312:
                # Hop to back lane (MD Up+C in YYH MD), then walk inward to reach center back-lane gimmicks
                m1, m2 = U | C, U | C
            elif target_x_norm is not None:
                # Walk toward side zone for up to ~115f (~full walk to lava/corner), then hold inside zone
                # so periodic gimmicks (e.g. interval_frames=240) catch the fighter during their active window!
                if target_x_norm < 0.36:
                    if f < min(n - 18, 418):
                        m1, m2 = L, L
                    elif add_jump and n - 18 <= f < n - 10:
                        m1, m2 = U | L, L
                elif target_x_norm > 0.64:
                    if f < min(n - 18, 418):
                        m1, m2 = R, R
                    elif add_jump and n - 18 <= f < n - 10:
                        m1, m2 = U | R, R
                else:
                    if f < min(n - 18, 365):
                        m1, m2 = R, L
                    elif add_jump and f < min(n - 18, 365) + 10:
                        m1, m2 = U, 0
            elif walk_to_center:
                if f < 340:
                    m1, m2 = R, L
                elif add_jump and f < 350:
                    m1, m2 = U, 0
        buf.extend(m1.to_bytes(2, "little"))
        buf.extend(m2.to_bytes(2, "little"))
    return bytes(buf)


def _ensure_ascii_temp_dir(subdir_name: str) -> Path:
    """Return a guaranteed pure-ASCII temp directory so C++ `stbi_write_png` / ANSI `fopen` never fails on CJK paths!"""
    candidates = [Path(tempfile.gettempdir())]
    if sys.platform == "win32":
        candidates.extend([Path("C:/Windows/Temp"), Path("C:/Temp")])
    for base in candidates:
        try:
            s = str(base.resolve())
            s.encode("ascii")
            d = base.resolve() / subdir_name
            d.mkdir(parents=True, exist_ok=True)
            return d
        except Exception:
            continue
    d = Path(tempfile.gettempdir()) / subdir_name
    d.mkdir(parents=True, exist_ok=True)
    return d


def _is_pure_ascii_path(p: Path) -> bool:
    try:
        str(p.resolve()).encode("ascii")
        return True
    except UnicodeEncodeError:
        return False


def _stage_ascii_copy_if_needed(pd: Path, ascii_tmp: Path) -> Path:
    """If `pd` contains non-ASCII chars or spaces, stage lightweight stage files into pure-ASCII dir for C++ DLL."""
    s = str(pd.resolve())
    if _is_pure_ascii_path(pd) and (" " not in s):
        return pd.resolve()
    staged = ascii_tmp / "stage_mod_ascii"
    if staged.exists():
        shutil.rmtree(staged, ignore_errors=True)
    staged.mkdir(parents=True, exist_ok=True)
    for fn in ("stage.json", "plane_b.png", "plane_a.png", "overlay.png", "bgm.wav"):
        src = pd / fn
        if src.is_file():
            shutil.copy2(src, staged / fn)
    return staged.resolve()


def _verify_and_commit_screenshot(dll_shot_p: Path, final_shot_p: Path) -> dict[str, Any]:
    """Decode-verify `dll_shot_p` via PIL and atomically copy to `final_shot_p` (even on CJK+space paths!)."""
    if not dll_shot_p.is_file() or dll_shot_p.stat().st_size < 64:
        return {
            "ok": False,
            "path": "",
            "width": 0,
            "height": 0,
            "decoded": False,
            "error": f"引擎未生成有效截图文件 ({dll_shot_p.name})",
        }
    try:
        with Image.open(dll_shot_p) as im:
            im.load()
            w, h = im.size
        if w <= 0 or h <= 0:
            raise ValueError(f"截图尺寸无效 ({w}x{h})")
        final_shot_p.parent.mkdir(parents=True, exist_ok=True)
        if dll_shot_p.resolve() != final_shot_p.resolve():
            atomic_write_bytes(final_shot_p, dll_shot_p.read_bytes())
        with Image.open(final_shot_p) as im2:
            im2.load()
            w2, h2 = im2.size
        return {
            "ok": True,
            "path": str(final_shot_p.resolve()),
            "width": w2,
            "height": h2,
            "decoded": True,
            "error": "",
        }
    except Exception as exc:
        return {
            "ok": False,
            "path": "",
            "width": 0,
            "height": 0,
            "decoded": False,
            "error": f"截图保存或解码失败: {exc}",
        }


_ACTIVE_PLAYTEST_LOCK = threading.Lock()
_ACTIVE_PLAYTEST_PROC: subprocess.Popen[Any] | None = None


def stop_active_playtest() -> dict[str, Any]:
    """Terminate any running interactive Stage Studio playtest window cleanly (zero orphan audio!)."""
    global _ACTIVE_PLAYTEST_PROC
    stopped_pid = None
    with _ACTIVE_PLAYTEST_LOCK:
        proc = _ACTIVE_PLAYTEST_PROC
        _ACTIVE_PLAYTEST_PROC = None
        if proc is not None and proc.poll() is None:
            stopped_pid = proc.pid
            try:
                proc.terminate()
                proc.wait(timeout=2.5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
    return {"ok": True, "stopped": stopped_pid is not None, "pid": stopped_pid}


def get_playtest_status() -> dict[str, Any]:
    with _ACTIVE_PLAYTEST_LOCK:
        proc = _ACTIVE_PLAYTEST_PROC
        alive = (proc is not None and proc.poll() is None)
        return {"ok": True, "running": alive, "pid": proc.pid if alive else None}


atexit.register(stop_active_playtest)


def _visible_win32_popen_kwargs() -> dict[str, Any]:
    """Ensure interactive SDL2/OpenGL window ALWAYS spawns visible (SW_SHOWNORMAL), defeating inherited SW_HIDE!"""
    if sys.platform != "win32":
        return {}
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 1  # SW_SHOWNORMAL
    return {
        "startupinfo": si,
        "creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    }


def _interactive_python_exe() -> str:
    py = Path(sys.executable)
    if sys.platform == "win32":
        pyw = py.with_name("pythonw.exe")
        if pyw.is_file():
            return str(pyw)
    return str(py)


def launch_stage_playtest(
    pid: str,
    *,
    p1_slug: str = "yusuke",
    p2_slug: str = "toguro",
    inspector: bool = True,
    stack_hd_packs: bool = True,
    headless: bool = False,
    headless_frames: int = 365,
    headless_shot_out: str | Path | None = None,
) -> dict[str, Any]:
    """Launch real `yyh_hd.dll` directly on this Stage Studio project (interactive or headless verify)."""
    if not HD_DLL.is_file():
        raise FileNotFoundError(f"未找到高清引擎 DLL: {HD_DLL}")
    from character_studio.mod_patcher import verify_official_rom

    rom_info = verify_official_rom()
    clean_id = sanitize_id(pid)
    pd = project_dir(clean_id).resolve()
    cfg = load_stage_config(clean_id)

    p1_idx = FIGHTER_SLUG_TO_ROM_IDX.get(str(p1_slug).lower(), 4)
    p2_idx = FIGHTER_SLUG_TO_ROM_IDX.get(str(p2_slug).lower(), 11)
    if p2_idx == p1_idx:
        p2_idx = 11 if p1_idx != 11 else 4

    hd_dirs = _get_enabled_hd_pack_dirs() if stack_hd_packs else []
    hd_packs_str = ";".join(str(p) for p in hd_dirs)

    if headless or headless_shot_out is not None:
        ascii_tmp = _ensure_ascii_temp_dir(f"yyh_stage_playtest_{clean_id}")
        shot_p = Path(headless_shot_out) if headless_shot_out else (pd / "playtest_shot.png")
        shot_p.parent.mkdir(parents=True, exist_ok=True)
        # Never allow a stale screenshot from an earlier run to masquerade as this run's output (S01/S02)
        if shot_p.is_file():
            try:
                shot_p.unlink()
            except OSError:
                pass
        dll_shot_p = ascii_tmp / "stage_shot.png"
        if dll_shot_p.is_file():
            try:
                dll_shot_p.unlink()
            except OSError:
                pass
        stage_mod_arg = _stage_ascii_copy_if_needed(pd, ascii_tmp)
        rep_bin = ascii_tmp / "stage_verify.bin"
        rep_bin.write_bytes(_build_stage_test_inputs(walk_to_center=True, total_frames=headless_frames))
        ver_json = ascii_tmp / "stage_verify.json"
        if ver_json.is_file():
            try:
                ver_json.unlink()
            except OSError:
                pass
        cfg_p = ascii_tmp / "stage_verify.cfg"
        st_dir = REPO_DIR / "hd_client" / "states"
        if not st_dir.is_dir():
            st_dir = REPO_DIR / "states"
        cfg_lines = [
            f"rom={rom_info['path']}",
            f"state_dir={st_dir.resolve()}",
            "mode=1v1",
            "replay_mode=1",
            "rec_ports=2",
            f"replay_file={rep_bin.resolve()}",
            f"replay_verify_out={ver_json.resolve()}",
            f"test_shot_out={dll_shot_p.resolve()}",
            "ai_p1=0",
            "ai_p2=0",
            "sound_on=0",
            "chromeless=1",
            "zoom=3",
            f"s0={p1_idx}",
            "s1=0",
            "s2=0",
            f"s3={p2_idx}",
            f"stage={int(cfg['base_stage_id'])}",
            f"stage_mod={stage_mod_arg}",
        ]
        if hd_packs_str:
            cfg_lines.append(f"hd_packs={hd_packs_str}")
        cfg_p.write_text("\n".join(cfg_lines) + "\n", encoding="utf-8")

        cli_args = ["yyh_hd", "--ai-cfg", str(cfg_p)]
        if inspector:
            cli_args.append("--hd-inspector")
        helper = _make_dll_runner_script(cli_args)
        _nw = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        res = subprocess.run([sys.executable, "-c", helper], cwd=str(REPO_DIR), capture_output=True, text=True, timeout=60, creationflags=_nw)
        verify_data: dict[str, Any] = {}
        if ver_json.is_file():
            try:
                verify_data = json.loads(ver_json.read_text(encoding="utf-8"))
            except Exception:
                pass
        shot_status = _verify_and_commit_screenshot(dll_shot_p, shot_p)
        eval_rep = evaluate_stage_verification(cfg, verify_data, audit_data=audit_project(clean_id))
        rendered_ok = bool(res.returncode == 0 and shot_status["ok"])
        return {
            "ok": bool(rendered_ok and eval_rep["ok"]),
            "rendered_ok": rendered_ok,
            "verified_ok": bool(eval_rep["ok"]),
            "returncode": res.returncode,
            "screenshot": shot_status["path"],
            "screenshot_status": shot_status,
            "verify": verify_data,
            "visual_checks": eval_rep["visual_checks"],
            "gimmick_verification": eval_rep["gimmick_verification"],
            "audio_review": eval_rep["audio_review"],
            "stdout": res.stdout[-2000:],
            "stderr": res.stderr[-1000:],
        }

    # Interactive live window launch:
    #   1. Auto-close any previous playtest window so zero orphan audio/windows ever accumulate!
    #   2. Pass --quick-battle <p1>,<p2>,<base_stage> to jump straight into combat ON the custom stage (<0.5s)!
    #   3. Use pythonw.exe + explicit SW_SHOWNORMAL so the SDL2 OpenGL window is ALWAYS visible & foreground!
    stop_active_playtest()
    cli_args = [
        "yyh_hd",
        "--rom", str(rom_info["path"]),
        "--stage-mod", str(pd),
        "--quick-battle", f"{p1_idx},{p2_idx},{int(cfg['base_stage_id'])}",
    ]
    if hd_packs_str:
        cli_args.extend(["--hd-packs", hd_packs_str])
    if inspector:
        cli_args.append("--hd-inspector")
    helper = _make_dll_runner_script(cli_args)
    proc = subprocess.Popen(
        [_interactive_python_exe(), "-c", helper],
        cwd=str(REPO_DIR),
        **_visible_win32_popen_kwargs(),
    )
    with _ACTIVE_PLAYTEST_LOCK:
        global _ACTIVE_PLAYTEST_PROC
        _ACTIVE_PLAYTEST_PROC = proc
    return {
        "ok": True,
        "pid": proc.pid,
        "stage_mod_dir": str(pd),
        "stacked_hd_packs": [p.name for p in hd_dirs],
        "quick_battle": f"{p1_slug} vs {p2_slug} (base={int(cfg['base_stage_id'])})",
        "hotkeys": "F5=快速重开 · Ctrl+F7=热重载地图与机关 · Ctrl+F8=实时机关探针HUD · F12=无损截图 · Esc=退出试玩",
    }


def verify_stage_gimmicks_isolated(
    pid: str,
    *,
    p1_slug: str = "yusuke",
    p2_slug: str = "toguro",
    headless_frames: int = 365,
) -> dict[str, Any]:
    """Run isolated single-gimmick verification in temporary clones so every gimmick gets its own real verdict (S01).

    NEVER modifies the original stage project on disk!
    """
    if not HD_DLL.is_file():
        raise FileNotFoundError(f"未找到高清引擎 DLL: {HD_DLL}")
    from character_studio.mod_patcher import verify_official_rom

    rom_info = verify_official_rom()
    clean_id = sanitize_id(pid)
    pd = project_dir(clean_id).resolve()
    cfg = load_stage_config(clean_id)
    enabled_gims = [g for g in (cfg.get("gimmicks") or []) if g.get("enabled", True)]

    p1_idx = FIGHTER_SLUG_TO_ROM_IDX.get(str(p1_slug).lower(), 4)
    p2_idx = FIGHTER_SLUG_TO_ROM_IDX.get(str(p2_slug).lower(), 11)
    if p2_idx == p1_idx:
        p2_idx = 11 if p1_idx != 11 else 4

    st_dir = REPO_DIR / "hd_client" / "states"
    if not st_dir.is_dir():
        st_dir = REPO_DIR / "states"

    base_run = launch_stage_playtest(
        clean_id,
        p1_slug=p1_slug,
        p2_slug=p2_slug,
        headless=True,
        headless_frames=headless_frames,
    )
    if len(enabled_gims) <= 1:
        return base_run

    ascii_root = _ensure_ascii_temp_dir(f"yyh_stage_gim_iso_{clean_id}")
    per_results: list[dict[str, Any]] = []
    for idx_g, g in enumerate(enabled_gims):
        sub_dir = ascii_root / f"g_{idx_g:02d}"
        if sub_dir.exists():
            shutil.rmtree(sub_dir, ignore_errors=True)
        sub_dir.mkdir(parents=True, exist_ok=True)
        for fn in ("plane_b.png", "plane_a.png", "overlay.png"):
            src = pd / fn
            if src.is_file():
                shutil.copy2(src, sub_dir / fn)
        iso_cfg = json.loads(json.dumps(cfg))
        iso_cfg["gimmicks"] = [json.loads(json.dumps(g))]
        (sub_dir / "stage.json").write_text(json.dumps(iso_cfg, ensure_ascii=False, indent=2), encoding="utf-8")

        x0 = float(g.get("x_min", 0.35))
        x1 = float(g.get("x_max", 0.65))
        x_mid = max(0.05, min(0.95, 0.5 * (x0 + x1)))
        req_lane = str(g.get("lane") or "both").strip().lower()
        iv_f = int(g.get("interval_frames") or 0)
        af_f = int(g.get("active_frames") or 30)
        # Give side zones and periodic gimmicks enough frames to walk into the zone AND span an active eruption window!
        run_frames = max(365, int(headless_frames))
        if x_mid < 0.30 or x_mid > 0.70:
            run_frames = max(run_frames, 430)
        if iv_f > 0:
            run_frames = max(run_frames, 340 + min(iv_f, 360) + min(af_f, 90))
        rep_bin = sub_dir / "iso_verify.bin"
        rep_bin.write_bytes(
            _build_stage_test_inputs(
                walk_to_center=True,
                total_frames=run_frames,
                target_x_norm=x_mid,
                target_lane=req_lane,
                add_jump=True,
            )
        )
        ver_json = sub_dir / "iso_verify.json"
        shot_tmp = sub_dir / "iso_shot.png"
        cfg_p = sub_dir / "iso_verify.cfg"
        cfg_lines = [
            f"rom={rom_info['path']}",
            f"state_dir={st_dir.resolve()}",
            "mode=1v1",
            "replay_mode=1",
            "rec_ports=2",
            f"replay_file={rep_bin.resolve()}",
            f"replay_verify_out={ver_json.resolve()}",
            f"test_shot_out={shot_tmp.resolve()}",
            "ai_p1=0",
            "ai_p2=0",
            "sound_on=0",
            "chromeless=1",
            "zoom=3",
            f"s0={p1_idx}",
            "s1=0",
            "s2=0",
            f"s3={p2_idx}",
            f"stage={int(cfg['base_stage_id'])}",
            f"stage_mod={sub_dir.resolve()}",
        ]
        cfg_p.write_text("\n".join(cfg_lines) + "\n", encoding="utf-8")
        helper = _make_dll_runner_script(["yyh_hd", "--ai-cfg", str(cfg_p)])
        _nw = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        r_iso = subprocess.run([sys.executable, "-c", helper], cwd=str(REPO_DIR), capture_output=True, text=True, timeout=60, creationflags=_nw)
        v_iso: dict[str, Any] = {}
        if ver_json.is_file():
            try:
                v_iso = json.loads(ver_json.read_text(encoding="utf-8"))
            except Exception:
                pass
        cs_i = v_iso.get("custom_stage") or {}
        trigs = int(cs_i.get("triggers", 0) or 0)
        passed_i = bool(r_iso.returncode == 0 and trigs > 0)

        # A6: Inspect observed fighter coordinates & lanes from yyh_hd.dll to distinguish
        # "conditions not met (not_reached)" vs "confirmed malfunction (fail)"!
        obs_fighters: list[dict[str, Any]] = []
        for frow in (v_iso.get("fighters") or []):
            if isinstance(frow, list) and len(frow) >= 18:
                sx_raw = int(frow[5])
                loff_val = int(frow[17])
                # Sprite screen X relative to center 288 across 440px arena_w (arena_half_w=220)
                est_xn = round(max(0.0, min(1.0, 0.5 + (sx_raw - 288.0) / 440.0)), 3)
                obs_fighters.append({
                    "slot": int(frow[0]),
                    "screen_x": sx_raw - 128,
                    "est_x_norm": est_xn,
                    "lane": "back" if loff_val < 0 else "front",
                    "loff": loff_val,
                })
        reached_x = bool(passed_i or any((x0 - 0.04) <= f["est_x_norm"] <= (x1 + 0.04) for f in obs_fighters))
        if req_lane in ("", "both", "all"):
            reached_lane = True
        else:
            reached_lane = bool(passed_i or any(f["lane"] == req_lane for f in obs_fighters))
        actual_play_frames = max(0, int(v_iso.get("total_frames") or run_frames) - 310)
        reached_phase = bool(passed_i or iv_f <= 0 or actual_play_frames >= iv_f)
        # Honesty guard (A6): yyh_hd.dll currently exports final-frame `screen_x` & `loff`, NOT per-frame
        # `world_x` vs `arena_center_wx` or `active_now` overlap. Therefore only continuous center-corridor
        # gimmicks (which fighters provably cross at spawn/walk) have proven reachability when triggers==0;
        # side-edge or periodic gimmicks with 0 triggers MUST be reported as `not_reached` (unconfirmed),
        # never falsely condemned as broken!
        is_center_continuous = bool(x0 <= 0.50 <= x1 and iv_f <= 0 and req_lane in ("", "both", "all", "front"))
        world_x_proven = bool(passed_i or is_center_continuous)
        conditions_met = bool(passed_i or (world_x_proven and reached_x and reached_lane and reached_phase))

        obs_xs = [f["est_x_norm"] for f in obs_fighters]
        obs_lanes = sorted({f["lane"] for f in obs_fighters})
        obs_summary = (
            f"终态 screen 估算 X≈[{min(obs_xs):.2f}..{max(obs_xs):.2f}] · 线位={'/'.join(obs_lanes)}"
            if obs_xs else "未采到角色坐标"
        )
        if passed_i:
            st_i = "pass"
            reason_i = f"隔离实测触发 {trigs} 次"
        elif not conditions_met:
            st_i = "not_reached"
            miss_parts: list[str] = []
            if not reached_x:
                miss_parts.append(f"未证实到达 X[{x0:.2f}..{x1:.2f}]")
            if not reached_lane:
                miss_parts.append(f"未证实进入 {req_lane} 线位")
            if not reached_phase:
                miss_parts.append(f"未证实覆盖周期活跃窗口(interval={iv_f}f)")
            if not world_x_proven and not miss_parts:
                miss_parts.append("无头探针仅含终态 screen_x，未证实 world_x 与周期激活窗口重叠")
            reason_i = f"触发条件未证实满足（{'；'.join(miss_parts)}，不足以判定机关失效，建议实机手操走位验证）"
        else:
            st_i = "fail"
            reason_i = f"已证实失效：测试角色已满足中心常驻区域与线位条件但仍触发 0 次（请检查触发参数）"

        per_results.append({
            "index": idx_g,
            "name": g.get("name") or f"机关 #{idx_g + 1}",
            "type": g.get("type") or "",
            "x_min": x0,
            "x_max": x1,
            "lane": req_lane,
            "triggers": trigs,
            "status": st_i,
            "passed": passed_i,
            "reachability": {
                "required_x_range": [x0, x1],
                "required_lane": req_lane,
                "interval_frames": iv_f,
                "observed_fighters": obs_fighters,
                "reached_x": reached_x,
                "reached_lane": reached_lane,
                "reached_phase": reached_phase,
                "world_x_proven": world_x_proven,
                "conditions_met": conditions_met,
                "summary": obs_summary,
            },
            "reason": reason_i,
        })

    eval_rep = evaluate_stage_verification(
        cfg,
        base_run.get("verify") or {},
        per_gimmick_results=per_results,
        audit_data=audit_project(clean_id),
    )
    return {
        **base_run,
        "ok": bool(base_run.get("rendered_ok") and eval_rep["ok"]),
        "verified_ok": bool(eval_rep["ok"]),
        "visual_checks": eval_rep["visual_checks"],
        "gimmick_verification": eval_rep["gimmick_verification"],
        "audio_review": eval_rep["audio_review"],
        "isolated_retest": True,
    }
