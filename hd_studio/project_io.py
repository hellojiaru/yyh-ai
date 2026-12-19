"""Workspace & HD Pack Project Manager for YYH HD Studio.

Supports:
  - Creating brand-new HD Packs (zero-asset init from user's local verified ROM and/or custom `.yyhchar` fighters)
  - Importing any existing `.yyhpack` / `.zip` / `hd_packs/<id>` pack into an editable frame-by-frame workspace
  - Editing individual frames, batch importing, sprite-sheet slicing, image processing & calibration
  - Independent HD authoring for ALL 11 Vanilla Fighters (1P..4P) AND ANY Custom `.yyhchar` Fighter
  - Full Pack OR Lightweight Incremental Patch Pack export (`.yyhpack`), Launcher installation & live `yyh_hd.dll` playtest!
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from character_studio.md_vdp import indexed_to_rgba
from character_studio.project_io import DEFAULT_P1_PALETTE
from character_studio.mod_patcher import (
    ROM_FIGHTER_SLOTS,
    build_runtime_mod_patch_from_project,
    build_runtime_mod_patch_from_yyhchar,
    get_official_rom_status,
    verify_official_rom,
)
from character_studio.storage_core import (
    atomic_write_bytes,
    atomic_write_json,
    create_project_snapshot,
    list_project_snapshots,
    load_project_review,
    project_write_lock,
    restore_project_snapshot,
    save_project_review,
    sync_project_revision,
)

from . import (
    CHAR_MODS_DIR,
    CHAR_STUDIO_PROJECTS_DIR,
    HD_PACKS_DIR,
    PROJECTS_DIR,
    REPO_DIR,
)
from .yl42 import (
    ALT_SKIN_PRESETS,
    BANK_TO_VANILLA,
    CUSTOM_CHAR_BANK_SENTINEL,
    PORTRAIT_ID_TO_VANILLA,
    SLUG_TO_VANILLA,
    STAGE_ID_TO_INFO,
    STAGES_CATALOG,
    VANILLA_FIGHTERS,
    auto_calibrate_hd_pose,
    check_white_fringe_ratio,
    decode_custom_fighter_bundle,
    defringe_alpha_halo,
    discover_custom_fighters,
    get_vanilla_l4_reference_bundle,
    grade_image,
    make_seamless_horizontal,
    pack_atlas_shelf,
    parse_yl42_bytes,
    recolor_alt_skin_image,
    serialize_yl42_bytes,
    strip_background_ref_guided,
    strip_chroma_background,
    trim_transparent_bbox,
)

try:
    from scripts.platform_runtime import resolve_hd_client_lib as _resolve_hd_lib
    HD_DLL = _resolve_hd_lib(REPO_DIR)
except Exception:
    HD_DLL = REPO_DIR / "hd_client" / "bin" / ("yyh_hd.dll" if sys.platform == "win32" else ("libyyh_hd.dylib" if sys.platform == "darwin" else "libyyh_hd.so"))
USER_SETTINGS_PATH = REPO_DIR / "user_settings.json"
_DEFAULT_PROJECTS_DIR = PROJECTS_DIR
_DEFAULT_HD_PACKS_DIR = HD_PACKS_DIR
_DEFAULT_USER_SETTINGS_PATH = USER_SETTINGS_PATH


def get_projects_dir() -> Path:
    if PROJECTS_DIR != _DEFAULT_PROJECTS_DIR:
        return PROJECTS_DIR
    env = os.environ.get("YYH_HD_PROJECTS_DIR", "").strip()
    return Path(env) if env else PROJECTS_DIR


def get_hd_packs_dir() -> Path:
    if HD_PACKS_DIR != _DEFAULT_HD_PACKS_DIR:
        return HD_PACKS_DIR
    env = os.environ.get("YYH_HD_PACKS_DIR", "").strip()
    return Path(env) if env else HD_PACKS_DIR


def get_user_settings_path() -> Path:
    if USER_SETTINGS_PATH != _DEFAULT_USER_SETTINGS_PATH:
        return USER_SETTINGS_PATH
    env = os.environ.get("YYH_USER_SETTINGS_PATH", "").strip()
    return Path(env) if env else USER_SETTINGS_PATH


def sanitize_id(raw: str, default: str = "hd_pack") -> str:
    s = re.sub(r"[^a-zA-Z0-9._-]+", "_", str(raw or "").strip()).strip("._-")
    return s[:64] or default


def project_dir(pid: str) -> Path:
    return get_projects_dir() / sanitize_id(pid)


def _list_hd_tracked_rel_paths(pd: Path) -> list[str]:
    rels: list[str] = []
    if not pd.is_dir():
        return rels
    for sub in ("fighters", "custom_fighters", "stages"):
        sdir = pd / sub
        if not sdir.is_dir():
            continue
        for fp in sorted(sdir.rglob("*")):
            if fp.is_file() and fp.suffix.lower() in (".json", ".png"):
                rels.append(fp.relative_to(pd).as_posix())
    return rels


def _sync_hd_revision(pd: Path, meta: dict[str, Any] | None = None, *, force_bump: bool = False) -> dict[str, Any]:
    if meta is None:
        pj = pd / "project.json"
        meta = json.loads(pj.read_text(encoding="utf-8")) if pj.is_file() else {}
    return sync_project_revision(pd, meta, _list_hd_tracked_rel_paths(pd), force_bump=force_bump)


def _sha1_bytes(raw: bytes) -> str:
    return hashlib.sha1(raw).hexdigest()[:16]


def _sha1_file(p: Path) -> str:
    if not p.is_file():
        return ""
    return _sha1_bytes(p.read_bytes())


def _now_str() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _parse_fighter_key(fkey: str) -> tuple[str, str, int]:
    """Parse fighter key into `(kind, base_id, color_slot)`.

    Examples:
      - `"yusuke"` -> `("vanilla", "yusuke", 0)`
      - `"yusuke_p2"` -> `("vanilla", "yusuke", 1)`
      - `"custom:azure_fang"` -> `("custom", "azure_fang", 0)`
      - `"custom:azure_fang:p2"` -> `("custom", "azure_fang", 1)`
    """
    k = str(fkey or "").strip()
    if k.startswith("custom:"):
        rest = k[len("custom:") :]
        m = re.match(r"^(.+?):p([1-4])$", rest, re.IGNORECASE)
        if m:
            return "custom", sanitize_id(m.group(1)), int(m.group(2)) - 1
        return "custom", sanitize_id(rest), 0
    m_v = re.match(r"^([a-z_]+)_p([1-4])$", k.lower())
    if m_v and m_v.group(1) in SLUG_TO_VANILLA:
        return "vanilla", m_v.group(1), int(m_v.group(2)) - 1
    if k.lower() in SLUG_TO_VANILLA:
        return "vanilla", k.lower(), 0
    # Fallback: treat unknown key as custom mod_id
    return "custom", sanitize_id(k), 0


def make_fighter_key(kind: str, base_id: str, color_slot: int = 0) -> str:
    cs = max(0, min(3, int(color_slot)))
    if kind == "vanilla":
        return base_id if cs == 0 else f"{base_id}_p{cs + 1}"
    return f"custom:{base_id}" if cs == 0 else f"custom:{base_id}:p{cs + 1}"


def _fighter_root_dir(pid: str, fkey: str) -> Path:
    kind, base_id, cs = _parse_fighter_key(fkey)
    pd = project_dir(pid)
    if kind == "vanilla":
        sub = base_id if cs == 0 else f"{base_id}_p{cs + 1}"
        return pd / "fighters" / sub
    sub = base_id if cs == 0 else f"{base_id}__p{cs + 1}"
    return pd / "custom_fighters" / sub


# =============================================================================
# 1. Project CRUD & Catalog Discovery
# =============================================================================
def load_project_meta(pid: str) -> dict[str, Any]:
    pj = project_dir(pid) / "project.json"
    if not pj.is_file():
        raise FileNotFoundError(f"找不到高清工程 '{pid}'")
    return json.loads(pj.read_text(encoding="utf-8"))


def save_project_meta(pid: str, meta: dict[str, Any]) -> dict[str, Any]:
    pd = project_dir(pid)
    pd.mkdir(parents=True, exist_ok=True)
    with project_write_lock(pd):
        meta["updated_at"] = _now_str()
        atomic_write_json(pd / "project.json", meta)
        _sync_hd_revision(pd, meta)
    return meta


def list_projects() -> list[dict[str, Any]]:
    pdir = get_projects_dir()
    if not pdir.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for d in sorted(pdir.iterdir(), key=lambda p: p.name.lower()):
        pj = d / "project.json"
        if not pj.is_file():
            continue
        try:
            meta = json.loads(pj.read_text(encoding="utf-8"))
            out.append(_summarize_project(d.name, meta))
        except Exception:
            continue
    return out


def _summarize_project(pid: str, meta: dict[str, Any]) -> dict[str, Any]:
    pd = project_dir(pid)
    van_cnt = len(meta.get("fighters", {}))
    cust_cnt = len(meta.get("custom_fighters", {}))
    hd_poses = 0
    mod_poses = 0
    total_poses = 0
    port_cnt = 0
    for fkey in list(meta.get("fighters", {}).keys()) + list(meta.get("custom_fighters", {}).keys()):
        fdir = _fighter_root_dir(pid, fkey)
        pjson = fdir / "poses.json"
        if pjson.is_file():
            try:
                plist = json.loads(pjson.read_text(encoding="utf-8")).get("poses", [])
                total_poses += len(plist)
                for p in plist:
                    if p.get("has_hd"):
                        hd_poses += 1
                    if p.get("modified"):
                        mod_poses += 1
            except Exception:
                pass
        if (fdir / "portrait.png").is_file():
            port_cnt += 1
    stages_dir = pd / "stages"
    stage_planes = 0
    if stages_dir.is_dir():
        for st in STAGES_CATALOG:
            sid = st["stage_id"]
            if (stages_dir / f"stage_{sid:02d}_plane_b.png").is_file():
                stage_planes += 1
            if (stages_dir / f"stage_{sid:02d}_plane_a.png").is_file():
                stage_planes += 1
    return {
        "id": pid,
        "name_zh": meta.get("name_zh") or meta.get("name") or pid,
        "name_en": meta.get("name_en") or meta.get("name") or pid,
        "version": meta.get("version", "1.0.0"),
        "author": meta.get("author", "Community"),
        "priority": int(meta.get("priority", 100)),
        "base_pack_id": meta.get("base_pack_id", ""),
        "vanilla_fighters_cnt": van_cnt,
        "custom_fighters_cnt": cust_cnt,
        "total_poses": total_poses,
        "hd_poses": hd_poses,
        "modified_poses": mod_poses,
        "portraits_cnt": port_cnt,
        "stage_planes_cnt": stage_planes,
        "updated_at": meta.get("updated_at", ""),
    }


def list_installed_hd_packs() -> list[dict[str, Any]]:
    """List installed external packs in `hd_packs/` available for 1-click import & secondary editing."""
    pdir = get_hd_packs_dir()
    if not pdir.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for d in sorted(pdir.iterdir(), key=lambda p: p.name.lower()):
        if not d.is_dir() or d.name.startswith((".", "_")):
            continue
        meta: dict[str, Any] = {}
        pj = d / "pack.json"
        if pj.is_file():
            try:
                meta = json.loads(pj.read_text(encoding="utf-8"))
            except Exception:
                pass
        stages_cnt = sum(
            1 for s in STAGES_CATALOG
            if (d / "stages" / f"stage_{s['stage_id']:02d}_plane_a.png").is_file()
            or (d / "stages" / f"stage_{s['stage_id']:02d}_plane_b.png").is_file()
        )
        portraits_cnt = sum(1 for c in range(1, 12) if (d / "portraits" / f"portrait_{c:02d}.png").is_file())
        fighters_cnt = len(list((d / "fighters").glob("*_l4_meta.bin"))) if (d / "fighters").is_dir() else 0
        custom_cnt = 0
        if (d / "custom_fighters").is_dir():
            for sub in (d / "custom_fighters").iterdir():
                if sub.is_dir() and ((sub / "l4_meta.bin").is_file() or (sub / "portrait.png").is_file()):
                    custom_cnt += 1
        if stages_cnt == 0 and portraits_cnt == 0 and fighters_cnt == 0 and custom_cnt == 0:
            continue
        out.append({
            "id": d.name,
            "path": str(d.resolve()),
            "name_zh": meta.get("name_zh") or meta.get("name") or d.name,
            "name_en": meta.get("name_en") or meta.get("name") or d.name,
            "version": meta.get("version", "1.0.0"),
            "author": meta.get("author", ""),
            "priority": int(meta.get("priority", 100)),
            "stages_cnt": stages_cnt,
            "portraits_cnt": portraits_cnt,
            "fighters_cnt": fighters_cnt,
            "custom_fighters_cnt": custom_cnt,
        })
    return out


def get_studio_catalog() -> dict[str, Any]:
    """Return full studio discovery catalog: ROM status, 11 vanilla fighters, 8 stages, custom mods, installed packs, alt-skin presets."""
    return {
        "rom_status": get_official_rom_status(),
        "vanilla_fighters": VANILLA_FIGHTERS,
        "stages": STAGES_CATALOG,
        "custom_fighters": discover_custom_fighters(),
        "installed_hd_packs": list_installed_hd_packs(),
        "projects": list_projects(),
        "alt_skin_presets": [
            {"id": k, "name_zh": v["name_zh"], "name_en": v["name_en"], "hue_shift": v["hue_shift"]}
            for k, v in ALT_SKIN_PRESETS.items()
        ],
    }


def create_project(
    pid: str,
    *,
    name_zh: str = "",
    name_en: str = "",
    author: str = "Community",
    version: str = "1.0.0",
    priority: int = 100,
    description_zh: str = "",
    description_en: str = "",
    init_vanilla_fighters: list[str] | None = None,
    init_custom_fighters: list[str] | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Create a brand-new HD Pack project (100% zero copyrighted assets on disk!)."""
    sid = sanitize_id(pid, default="my_hd_pack")
    pd = project_dir(sid)
    if pd.exists():
        if not overwrite:
            raise ValueError(f"工程 '{sid}' 已存在，请更换 ID 或启用覆盖。")
        shutil.rmtree(pd)
    pd.mkdir(parents=True, exist_ok=True)
    (pd / "fighters").mkdir(exist_ok=True)
    (pd / "custom_fighters").mkdir(exist_ok=True)
    (pd / "stages").mkdir(exist_ok=True)

    meta: dict[str, Any] = {
        "schema_version": 1,
        "id": sid,
        "name": name_en or name_zh or sid,
        "name_zh": name_zh or name_en or sid,
        "name_en": name_en or name_zh or sid,
        "version": version or "1.0.0",
        "author": author or "Community",
        "priority": int(priority),
        "description_zh": description_zh or "",
        "description_en": description_en or "",
        "base_pack_id": "",
        "base_priority": 0,
        "fighters": {},
        "custom_fighters": {},
        "stages": {},
        "created_at": _now_str(),
        "updated_at": _now_str(),
    }
    save_project_meta(sid, meta)

    if init_vanilla_fighters:
        targets = [f["slug"] for f in VANILLA_FIGHTERS] if ("all" in init_vanilla_fighters) else init_vanilla_fighters
        for slug in targets:
            if slug in SLUG_TO_VANILLA:
                add_fighter_to_project(sid, slug, kind="vanilla", color_slot=0)

    if init_custom_fighters:
        for mid in init_custom_fighters:
            add_fighter_to_project(sid, mid, kind="custom", color_slot=0)

    return get_project_detail(sid)


def delete_project(pid: str) -> bool:
    pd = project_dir(pid)
    if not pd.is_dir():
        return False
    shutil.rmtree(pd)
    return True


def update_project_meta(pid: str, patch: dict[str, Any]) -> dict[str, Any]:
    meta = load_project_meta(pid)
    for k in ("name", "name_zh", "name_en", "version", "author", "description_zh", "description_en"):
        if k in patch and patch[k] is not None:
            meta[k] = str(patch[k])
    if "priority" in patch and patch["priority"] is not None:
        meta["priority"] = max(1, min(999, int(patch["priority"])))
    if not meta.get("name"):
        meta["name"] = meta.get("name_en") or meta.get("name_zh") or pid
    save_project_meta(pid, meta)
    return meta


# =============================================================================
# 2. Adding Vanilla & Custom `.yyhchar` Fighters to a Project
# =============================================================================
def add_fighter_to_project(
    pid: str,
    target_id: str,
    *,
    kind: str = "vanilla",
    color_slot: int = 0,
    source_path: str | Path | None = None,
    include_duplicate_hashes: bool = False,
) -> dict[str, Any]:
    """Register a Vanilla Fighter (1P..4P) OR Custom `.yyhchar` Fighter in the project with full pose metadata."""
    meta = load_project_meta(pid)
    cs = max(0, min(3, int(color_slot)))

    if kind == "vanilla":
        slug = target_id.lower()
        if slug not in SLUG_TO_VANILLA:
            raise ValueError(f"未知原版角色: {target_id}")
        vinfo = SLUG_TO_VANILLA[slug]
        fkey = make_fighter_key("vanilla", slug, cs)
        fdir = _fighter_root_dir(pid, fkey)
        (fdir / "frames").mkdir(parents=True, exist_ok=True)

        poses: list[dict[str, Any]] = []
        animations: list[dict[str, Any]] = []
        rom_ok = False
        try:
            bundle = get_vanilla_l4_reference_bundle(slug)
            rom_ok = True
            animations = bundle["animations"]
            for ridx in bundle["pose_order"]:
                vp = dict(bundle["poses_by_ridx"][ridx])
                if vp.get("is_duplicate_hash") and not include_duplicate_hashes:
                    continue
                vp.update({
                    "has_hd": False,
                    "modified": False,
                    "base_sha1": "",
                    "hd_sha1": "",
                    "hd_w": 0,
                    "hd_h": 0,
                })
                poses.append(vp)
        except Exception:
            poses = []

        pdoc = {
            "kind": "vanilla",
            "fighter_key": fkey,
            "slug": slug,
            "slot": vinfo["slot"],
            "rom_idx": vinfo["rom_idx"],
            "char_bank": vinfo["bank_addr"],
            "color_slot": cs,
            "name_zh": vinfo["name_zh"] + (f" ({cs + 1}P)" if cs > 0 else ""),
            "name_en": vinfo["name_en"] + (f" (P{cs + 1})" if cs > 0 else ""),
            "portrait_id": vinfo["portrait_id"],
            "rom_initialized": rom_ok,
            "poses": poses,
            "animations": animations,
        }
        (fdir / "poses.json").write_text(json.dumps(pdoc, ensure_ascii=False, indent=2), encoding="utf-8")
        meta.setdefault("fighters", {})[fkey] = {
            "slug": slug,
            "color_slot": cs,
            "char_bank": vinfo["bank_addr"],
            "name_zh": pdoc["name_zh"],
            "name_en": pdoc["name_en"],
            "portrait_id": vinfo["portrait_id"],
        }
        save_project_meta(pid, meta)
        return get_fighter_detail(pid, fkey)

    # Custom `.yyhchar` / Character Studio fighter
    mid = sanitize_id(target_id)
    bundle = decode_custom_fighter_bundle(mid, source_path=source_path)
    fkey = make_fighter_key("custom", mid, cs)
    fdir = _fighter_root_dir(pid, fkey)
    (fdir / "frames").mkdir(parents=True, exist_ok=True)

    poses = []
    for cp in bundle["poses"]:
        rec = dict(cp)
        rec.update({
            "has_hd": False,
            "modified": False,
            "base_sha1": "",
            "hd_sha1": "",
            "hd_w": 0,
            "hd_h": 0,
        })
        poses.append(rec)

    pdoc = {
        "kind": "custom",
        "fighter_key": fkey,
        "mod_id": mid,
        "color_slot": cs,
        "char_bank": CUSTOM_CHAR_BANK_SENTINEL,
        "name_zh": bundle["name"] + (f" ({cs + 1}P)" if cs > 0 else ""),
        "name_en": bundle["name"] + (f" (P{cs + 1})" if cs > 0 else ""),
        "kanji": bundle["kanji"],
        "project_kind": bundle["project_kind"],
        "vanilla_slot": bundle["vanilla_slot"],
        "source_path": bundle["source_path"],
        "poses": poses,
        "animations": bundle["animations"],
    }
    (fdir / "poses.json").write_text(json.dumps(pdoc, ensure_ascii=False, indent=2), encoding="utf-8")
    meta.setdefault("custom_fighters", {})[fkey] = {
        "mod_id": mid,
        "color_slot": cs,
        "name_zh": pdoc["name_zh"],
        "name_en": pdoc["name_en"],
        "kanji": bundle["kanji"],
        "project_kind": bundle["project_kind"],
        "vanilla_slot": bundle["vanilla_slot"],
        "source_path": bundle["source_path"],
    }
    save_project_meta(pid, meta)
    return get_fighter_detail(pid, fkey)


def remove_fighter_from_project(pid: str, fkey: str) -> bool:
    meta = load_project_meta(pid)
    kind, _, _ = _parse_fighter_key(fkey)
    bucket = "fighters" if kind == "vanilla" else "custom_fighters"
    removed = meta.get(bucket, {}).pop(fkey, None) is not None
    fdir = _fighter_root_dir(pid, fkey)
    if fdir.is_dir():
        shutil.rmtree(fdir, ignore_errors=True)
        removed = True
    save_project_meta(pid, meta)
    return removed


# =============================================================================
# 3. Import Existing HD Pack (Unpack Atlas + Stages + Portraits for Remixing!)
# =============================================================================
def _unpack_yl42_into_fighter_dir(
    meta_bytes: bytes,
    atlas_bytes: bytes,
    fdir: Path,
    *,
    kind: str,
    fkey: str,
    slug_or_mod_id: str,
    color_slot: int,
    rom_bundle: dict[str, Any] | None = None,
    custom_bundle: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Slice a packed `*_l4_atlas.png` + `*_l4_meta.bin` (`YL42`) into editable single-frame RGBA PNGs."""
    parsed = parse_yl42_bytes(meta_bytes)
    atlas = Image.open(io.BytesIO(atlas_bytes)).convert("RGBA")
    aw, ah = atlas.size
    (fdir / "frames").mkdir(parents=True, exist_ok=True)
    (fdir / "base_frames").mkdir(parents=True, exist_ok=True)

    # Deduplicate shared UV rects for custom fighters where multiple rom_idx point to the same frame
    ridx_to_custom_pid: dict[int, str] = {}
    custom_pose_map: dict[str, dict[str, Any]] = {}
    if custom_bundle is not None:
        for cp in custom_bundle["poses"]:
            custom_pose_map[cp["pose_id"]] = cp
            for r in cp.get("rom_indices", [cp["rom_idx"]]):
                ridx_to_custom_pid[int(r)] = cp["pose_id"]

    poses_out: list[dict[str, Any]] = []
    seen_pose_ids: dict[str, dict[str, Any]] = {}

    for rec in parsed["poses"]:
        ridx = int(rec["rom_idx"])
        if kind == "custom" and ridx in ridx_to_custom_pid:
            pose_id = ridx_to_custom_pid[ridx]
        else:
            pose_id = f"pose_{ridx:03d}"

        if pose_id in seen_pose_ids:
            if ridx not in seen_pose_ids[pose_id]["rom_indices"]:
                seen_pose_ids[pose_id]["rom_indices"].append(ridx)
            continue

        x0 = max(0, min(aw - 1, int(round(rec["u0"] * aw))))
        y0 = max(0, min(ah - 1, int(round(rec["v0"] * ah))))
        x1 = max(x0 + 1, min(aw, int(round(rec["u1"] * aw))))
        y1 = max(y0 + 1, min(ah, int(round(rec["v1"] * ah))))
        crop = atlas.crop((x0, y0, x1, y1))

        buf = io.BytesIO()
        crop.save(buf, format="PNG")
        png_bytes = buf.getvalue()
        sha = _sha1_bytes(png_bytes)

        (fdir / "frames" / f"{pose_id}.png").write_bytes(png_bytes)
        (fdir / "base_frames" / f"{pose_id}.png").write_bytes(png_bytes)

        label = f"Pose #{ridx:03d}"
        anim_tags: list[str] = []
        if rom_bundle is not None and ridx in rom_bundle["poses_by_ridx"]:
            vp = rom_bundle["poses_by_ridx"][ridx]
            label = vp["label"]
            anim_tags = vp["anim_tags"]
        elif pose_id in custom_pose_map:
            label = custom_pose_map[pose_id]["label"]
            anim_tags = custom_pose_map[pose_id]["anim_tags"]

        base_calib = {
            "off_x": rec["off_x"],
            "off_y": rec["off_y"],
            "draw_w": rec["draw_w"],
            "draw_h": rec["draw_h"],
            "flags": rec["flags"],
        }
        pentry = {
            "pose_id": pose_id,
            "rom_idx": ridx,
            "rom_indices": [ridx],
            "hash_r": rec["hash_r"],
            "hash_l": rec["hash_l"],
            "md_w": rec["md_w"],
            "md_h": rec["md_h"],
            "flags": rec["flags"],
            "off_x": rec["off_x"],
            "off_y": rec["off_y"],
            "draw_w": rec["draw_w"],
            "draw_h": rec["draw_h"],
            "base_calib": base_calib,
            "label": label,
            "anim_tags": anim_tags,
            "has_hd": True,
            "modified": False,
            "base_sha1": sha,
            "hd_sha1": sha,
            "hd_w": crop.width,
            "hd_h": crop.height,
        }
        seen_pose_ids[pose_id] = pentry
        poses_out.append(pentry)

    # Also append any missing poses from ROM/custom bundle as unedited (has_hd=False) so user can fill gaps!
    if rom_bundle is not None:
        existing_ridx = {int(p["rom_idx"]) for p in poses_out}
        for ridx in rom_bundle["pose_order"]:
            vp = rom_bundle["poses_by_ridx"][ridx]
            if ridx in existing_ridx or vp.get("is_duplicate_hash"):
                continue
            pentry = dict(vp)
            pentry.update({
                "has_hd": False, "modified": False, "base_sha1": "", "hd_sha1": "", "hd_w": 0, "hd_h": 0,
            })
            poses_out.append(pentry)
    elif custom_bundle is not None:
        for cp in custom_bundle["poses"]:
            if cp["pose_id"] in seen_pose_ids:
                # Ensure all rom_indices from custom bundle are linked
                for r in cp.get("rom_indices", []):
                    if r not in seen_pose_ids[cp["pose_id"]]["rom_indices"]:
                        seen_pose_ids[cp["pose_id"]]["rom_indices"].append(r)
                continue
            pentry = dict(cp)
            pentry.update({
                "has_hd": False, "modified": False, "base_sha1": "", "hd_sha1": "", "hd_w": 0, "hd_h": 0,
            })
            poses_out.append(pentry)

    poses_out.sort(key=lambda p: (int(p["rom_idx"]), str(p["pose_id"])))

    if kind == "vanilla":
        vinfo = SLUG_TO_VANILLA[slug_or_mod_id]
        pdoc = {
            "kind": "vanilla",
            "fighter_key": fkey,
            "slug": slug_or_mod_id,
            "slot": vinfo["slot"],
            "rom_idx": vinfo["rom_idx"],
            "char_bank": parsed["char_bank"],
            "color_slot": color_slot,
            "name_zh": vinfo["name_zh"] + (f" ({color_slot + 1}P)" if color_slot > 0 else ""),
            "name_en": vinfo["name_en"] + (f" (P{color_slot + 1})" if color_slot > 0 else ""),
            "portrait_id": vinfo["portrait_id"],
            "rom_initialized": rom_bundle is not None,
            "poses": poses_out,
            "animations": rom_bundle["animations"] if rom_bundle else [],
        }
    else:
        pdoc = {
            "kind": "custom",
            "fighter_key": fkey,
            "mod_id": slug_or_mod_id,
            "color_slot": color_slot,
            "char_bank": CUSTOM_CHAR_BANK_SENTINEL,
            "name_zh": (custom_bundle["name"] if custom_bundle else slug_or_mod_id) + (f" ({color_slot + 1}P)" if color_slot > 0 else ""),
            "name_en": (custom_bundle["name"] if custom_bundle else slug_or_mod_id) + (f" (P{color_slot + 1})" if color_slot > 0 else ""),
            "kanji": custom_bundle["kanji"] if custom_bundle else "",
            "project_kind": custom_bundle["project_kind"] if custom_bundle else "original",
            "vanilla_slot": custom_bundle["vanilla_slot"] if custom_bundle else None,
            "source_path": custom_bundle["source_path"] if custom_bundle else "",
            "poses": poses_out,
            "animations": custom_bundle["animations"] if custom_bundle else [],
        }
    (fdir / "poses.json").write_text(json.dumps(pdoc, ensure_ascii=False, indent=2), encoding="utf-8")
    return pdoc


def import_existing_hd_pack(
    *,
    source_pack_id: str = "",
    zip_path: str | Path | None = None,
    zip_bytes: bytes | None = None,
    new_project_id: str = "",
    overwrite: bool = False,
) -> dict[str, Any]:
    """Import an existing installed HD pack (`hd_packs/<id>`) OR `.yyhpack`/`.zip` into an editable Studio project!"""
    tmp_dir: Path | None = None
    try:
        if source_pack_id:
            src_dir = HD_PACKS_DIR / sanitize_id(source_pack_id)
            if not src_dir.is_dir():
                raise FileNotFoundError(f"未在 hd_packs/ 中找到扩展包: {source_pack_id}")
            pack_root = src_dir
            default_pid = f"{src_dir.name}_remix"
        else:
            raw_z = zip_bytes if zip_bytes is not None else Path(zip_path or "").read_bytes()
            tmp_dir = Path(tempfile.mkdtemp(prefix="yyh_hd_unpack_"))
            with zipfile.ZipFile(io.BytesIO(raw_z), "r") as zf:
                members = [m for m in zf.infolist() if m.filename and not m.filename.startswith("__MACOSX/")]
                known = {"pack.json", "stages", "portraits", "fighters", "custom_fighters"}
                norm = []
                for m in members:
                    parts = [seg for seg in m.filename.replace("\\", "/").split("/") if seg and seg != "."]
                    if any(seg == ".." for seg in parts) or m.filename.startswith("/"):
                        raise ValueError(f"安全拦截：非法路径 {m.filename}")
                    if parts:
                        norm.append((m, parts))
                top_names = {pts[0] for _, pts in norm}
                strip = ""
                if len(top_names) == 1:
                    only = next(iter(top_names))
                    if only.lower() not in known:
                        secs = {pts[1].lower() for _, pts in norm if len(pts) >= 2}
                        if secs & known:
                            strip = only
                for m, pts in norm:
                    rel = pts[1:] if strip else pts
                    if not rel:
                        continue
                    dst = tmp_dir / Path(*rel)
                    if m.is_dir():
                        dst.mkdir(parents=True, exist_ok=True)
                    else:
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        with zf.open(m, "r") as sf, dst.open("wb") as df:
                            shutil.copyfileobj(sf, df)
            pack_root = tmp_dir
            default_pid = sanitize_id(Path(zip_path).stem + "_remix") if zip_path else "imported_hd_remix"

        # Read source pack.json if present
        src_meta: dict[str, Any] = {}
        if (pack_root / "pack.json").is_file():
            try:
                src_meta = json.loads((pack_root / "pack.json").read_text(encoding="utf-8"))
            except Exception:
                src_meta = {}

        base_pack_id = str(src_meta.get("id") or source_pack_id or pack_root.name)
        base_priority = int(src_meta.get("priority", 80))
        pid = sanitize_id(new_project_id or default_pid)
        pd = project_dir(pid)
        if pd.exists():
            if not overwrite:
                # Auto-suffix to avoid clobbering
                idx = 2
                while project_dir(f"{pid}_{idx}").exists():
                    idx += 1
                pid = f"{pid}_{idx}"
                pd = project_dir(pid)
            else:
                shutil.rmtree(pd)

        pd.mkdir(parents=True, exist_ok=True)
        (pd / "fighters").mkdir(exist_ok=True)
        (pd / "custom_fighters").mkdir(exist_ok=True)
        (pd / "stages").mkdir(exist_ok=True)
        (pd / "stages" / "base").mkdir(exist_ok=True)

        meta: dict[str, Any] = {
            "schema_version": 1,
            "id": pid,
            "name": f"{src_meta.get('name_en') or src_meta.get('name') or base_pack_id} (Remix)",
            "name_zh": f"{src_meta.get('name_zh') or src_meta.get('name') or base_pack_id}（二创改版）",
            "name_en": f"{src_meta.get('name_en') or src_meta.get('name') or base_pack_id} (Remix)",
            "version": "1.0.0",
            "author": "Community Remix",
            "priority": min(999, max(base_priority + 20, 100)),
            "description_zh": f"基于 {base_pack_id} 解包二创的高清扩展包。",
            "description_en": f"Community HD Pack remix based on {base_pack_id}.",
            "base_pack_id": base_pack_id,
            "base_priority": base_priority,
            "fighters": {},
            "custom_fighters": {},
            "stages": {},
            "created_at": _now_str(),
            "updated_at": _now_str(),
        }

        # 1. Import Stages
        src_stages = pack_root / "stages"
        if src_stages.is_dir():
            for st in STAGES_CATALOG:
                sid = st["stage_id"]
                st_entry: dict[str, Any] = {}
                for pl in ("plane_b", "plane_a"):
                    sf = src_stages / f"stage_{sid:02d}_{pl}.png"
                    if sf.is_file():
                        raw = sf.read_bytes()
                        sha = _sha1_bytes(raw)
                        (pd / "stages" / sf.name).write_bytes(raw)
                        (pd / "stages" / "base" / sf.name).write_bytes(raw)
                        st_entry[pl] = {"has_hd": True, "modified": False, "base_sha1": sha, "hd_sha1": sha}
                if st_entry:
                    meta["stages"][str(sid)] = st_entry

        # 2. Import Vanilla L4 Fighters (`fighters/*_l4_meta.bin`)
        src_fighters = pack_root / "fighters"
        if src_fighters.is_dir():
            for mf in sorted(src_fighters.glob("*_l4_meta.bin"), key=lambda p: p.name.lower()):
                af = mf.with_name(mf.name.replace("_l4_meta.bin", "_l4_atlas.png"))
                if not af.is_file():
                    continue
                mbytes = mf.read_bytes()
                parsed_hdr = parse_yl42_bytes(mbytes)
                vinfo = BANK_TO_VANILLA.get(parsed_hdr["char_bank"])
                if vinfo is None:
                    continue
                slug = vinfo["slug"]
                cs = parsed_hdr["color_slot"]
                if "_p2_l4_meta.bin" in mf.name.lower():
                    cs = 1
                elif "_p3_l4_meta.bin" in mf.name.lower():
                    cs = 2
                elif "_p4_l4_meta.bin" in mf.name.lower():
                    cs = 3
                fkey = make_fighter_key("vanilla", slug, cs)
                fdir = _fighter_root_dir(pid, fkey)
                rom_bundle = None
                try:
                    rom_bundle = get_vanilla_l4_reference_bundle(slug)
                except Exception:
                    rom_bundle = None
                pdoc = _unpack_yl42_into_fighter_dir(
                    mbytes, af.read_bytes(), fdir,
                    kind="vanilla", fkey=fkey, slug_or_mod_id=slug, color_slot=cs,
                    rom_bundle=rom_bundle,
                )
                meta["fighters"][fkey] = {
                    "slug": slug, "color_slot": cs, "char_bank": vinfo["bank_addr"],
                    "name_zh": pdoc["name_zh"], "name_en": pdoc["name_en"], "portrait_id": vinfo["portrait_id"],
                }

        # 3. Import Vanilla Portraits (`portraits/portrait_01..11.png`)
        src_ports = pack_root / "portraits"
        if src_ports.is_dir():
            for cid in range(1, 12):
                pf = src_ports / f"portrait_{cid:02d}.png"
                if not pf.is_file():
                    continue
                vinfo = PORTRAIT_ID_TO_VANILLA[cid]
                slug = vinfo["slug"]
                fkey = make_fighter_key("vanilla", slug, 0)
                if fkey not in meta["fighters"]:
                    # Ensure fighter folder exists even for L3-only portrait packs!
                    save_project_meta(pid, meta)
                    add_fighter_to_project(pid, slug, kind="vanilla", color_slot=0)
                    meta = load_project_meta(pid)
                fdir = _fighter_root_dir(pid, fkey)
                raw = pf.read_bytes()
                sha = _sha1_bytes(raw)
                (fdir / "portrait.png").write_bytes(raw)
                (fdir / "base_portrait.png").write_bytes(raw)
                meta["fighters"][fkey]["portrait_base_sha1"] = sha
                meta["fighters"][fkey]["portrait_hd_sha1"] = sha
                meta["fighters"][fkey]["portrait_modified"] = False

        # 4. Import Custom Fighters (`custom_fighters/<mod_id>/`)
        src_cf = pack_root / "custom_fighters"
        if src_cf.is_dir():
            for sub in sorted(src_cf.iterdir(), key=lambda p: p.name.lower()):
                if not sub.is_dir():
                    continue
                mid = sanitize_id(sub.name)
                custom_bundle = None
                try:
                    custom_bundle = decode_custom_fighter_bundle(mid)
                except Exception:
                    custom_bundle = None
                for cs, mname in ((0, "l4_meta.bin"), (1, "p2_l4_meta.bin"), (2, "p3_l4_meta.bin"), (3, "p4_l4_meta.bin")):
                    mf = sub / mname
                    af = sub / mname.replace("meta.bin", "atlas.png")
                    if not mf.is_file() or not af.is_file():
                        continue
                    fkey = make_fighter_key("custom", mid, cs)
                    fdir = _fighter_root_dir(pid, fkey)
                    pdoc = _unpack_yl42_into_fighter_dir(
                        mf.read_bytes(), af.read_bytes(), fdir,
                        kind="custom", fkey=fkey, slug_or_mod_id=mid, color_slot=cs,
                        custom_bundle=custom_bundle,
                    )
                    meta["custom_fighters"][fkey] = {
                        "mod_id": mid, "color_slot": cs,
                        "name_zh": pdoc["name_zh"], "name_en": pdoc["name_en"],
                        "kanji": pdoc.get("kanji", ""), "project_kind": pdoc.get("project_kind", "original"),
                        "vanilla_slot": pdoc.get("vanilla_slot"), "source_path": pdoc.get("source_path", ""),
                    }
                pf = sub / "portrait.png"
                if pf.is_file():
                    fkey0 = make_fighter_key("custom", mid, 0)
                    fdir0 = _fighter_root_dir(pid, fkey0)
                    fdir0.mkdir(parents=True, exist_ok=True)
                    raw = pf.read_bytes()
                    sha = _sha1_bytes(raw)
                    (fdir0 / "portrait.png").write_bytes(raw)
                    (fdir0 / "base_portrait.png").write_bytes(raw)
                    if fkey0 not in meta["custom_fighters"]:
                        meta["custom_fighters"][fkey0] = {
                            "mod_id": mid, "color_slot": 0, "name_zh": mid, "name_en": mid,
                        }
                    meta["custom_fighters"][fkey0]["portrait_base_sha1"] = sha
                    meta["custom_fighters"][fkey0]["portrait_hd_sha1"] = sha
                    meta["custom_fighters"][fkey0]["portrait_modified"] = False

        save_project_meta(pid, meta)
        return get_project_detail(pid)
    finally:
        if tmp_dir is not None:
            shutil.rmtree(tmp_dir, ignore_errors=True)


# =============================================================================
# 4. Reading Project, Fighter, Pose & Reference Data
# =============================================================================
def get_project_detail(pid: str) -> dict[str, Any]:
    meta = load_project_meta(pid)
    pd = project_dir(pid)

    fighters_summary: list[dict[str, Any]] = []
    for bucket, kind in (("fighters", "vanilla"), ("custom_fighters", "custom")):
        for fkey, finfo in meta.get(bucket, {}).items():
            fdir = _fighter_root_dir(pid, fkey)
            pjson = fdir / "poses.json"
            total_p = hd_p = mod_p = 0
            if pjson.is_file():
                try:
                    plist = json.loads(pjson.read_text(encoding="utf-8")).get("poses", [])
                    total_p = len(plist)
                    hd_p = sum(1 for x in plist if x.get("has_hd"))
                    mod_p = sum(1 for x in plist if x.get("modified"))
                except Exception:
                    pass
            has_port = (fdir / "portrait.png").is_file()
            fighters_summary.append({
                "fighter_key": fkey,
                "kind": kind,
                "slug": finfo.get("slug") or finfo.get("mod_id") or fkey,
                "mod_id": finfo.get("mod_id", ""),
                "color_slot": int(finfo.get("color_slot", 0)),
                "name_zh": finfo.get("name_zh", fkey),
                "name_en": finfo.get("name_en", fkey),
                "portrait_id": finfo.get("portrait_id"),
                "has_portrait_hd": has_port,
                "portrait_modified": bool(finfo.get("portrait_modified", False)),
                "total_poses": total_p,
                "hd_poses": hd_p,
                "modified_poses": mod_p,
            })

    stages_summary: list[dict[str, Any]] = []
    st_meta = meta.get("stages", {})
    for st in STAGES_CATALOG:
        sid = st["stage_id"]
        srec = st_meta.get(str(sid), {})
        has_b = (pd / "stages" / f"stage_{sid:02d}_plane_b.png").is_file()
        has_a = (pd / "stages" / f"stage_{sid:02d}_plane_a.png").is_file()
        stages_summary.append({
            **st,
            "has_plane_b": has_b,
            "has_plane_a": has_a,
            "plane_b_modified": bool(srec.get("plane_b", {}).get("modified", False)),
            "plane_a_modified": bool(srec.get("plane_a", {}).get("modified", False)),
        })

    rev_info = _sync_hd_revision(pd, meta)
    return {
        "meta": meta,
        "summary": _summarize_project(pid, meta),
        "fighters": fighters_summary,
        "stages": stages_summary,
        "revision": rev_info["revision"],
        "snapshots": list_hd_snapshots(pid),
        "review": get_hd_review(pid),
    }


def _load_fighter_pdoc(pid: str, fkey: str) -> dict[str, Any]:
    fdir = _fighter_root_dir(pid, fkey)
    pj = fdir / "poses.json"
    if not pj.is_file():
        raise FileNotFoundError(f"工程 '{pid}' 中未找到角色 '{fkey}'")
    return json.loads(pj.read_text(encoding="utf-8"))


def _save_fighter_pdoc(pid: str, fkey: str, pdoc: dict[str, Any]) -> None:
    fdir = _fighter_root_dir(pid, fkey)
    fdir.mkdir(parents=True, exist_ok=True)
    (fdir / "poses.json").write_text(json.dumps(pdoc, ensure_ascii=False, indent=2), encoding="utf-8")


def get_fighter_detail(pid: str, fkey: str) -> dict[str, Any]:
    pdoc = _load_fighter_pdoc(pid, fkey)
    fdir = _fighter_root_dir(pid, fkey)
    has_port = (fdir / "portrait.png").is_file()
    has_base_port = (fdir / "base_portrait.png").is_file()
    meta = load_project_meta(pid)
    kind, _, _ = _parse_fighter_key(fkey)
    finfo = meta.get("fighters" if kind == "vanilla" else "custom_fighters", {}).get(fkey, {})
    return {
        **pdoc,
        "has_portrait_hd": has_port,
        "has_base_portrait": has_base_port,
        "portrait_modified": bool(finfo.get("portrait_modified", False)),
        "hd_poses": sum(1 for p in pdoc.get("poses", []) if p.get("has_hd")),
        "modified_poses": sum(1 for p in pdoc.get("poses", []) if p.get("modified")),
    }


def _find_pose_entry(pdoc: dict[str, Any], pose_id: str) -> dict[str, Any]:
    for p in pdoc.get("poses", []):
        if p["pose_id"] == pose_id:
            return p
    # Also accept raw numeric rom_idx like "1" or "001"
    if str(pose_id).isdigit():
        ri = int(pose_id)
        for p in pdoc.get("poses", []):
            if int(p["rom_idx"]) == ri:
                return p
    raise KeyError(f"找不到姿势帧 '{pose_id}'")


def get_pose_reference_png(pid: str, fkey: str, pose_id: str, *, scale: int = 4) -> bytes:
    """Decode & render 1x/Nx crisp pixel reference PNG live in volatile RAM (ZERO ROM art saved to disk!)."""
    pdoc = _load_fighter_pdoc(pid, fkey)
    pentry = _find_pose_entry(pdoc, pose_id)
    kind, base_id, cs = _parse_fighter_key(fkey)
    pal_key = f"p{cs + 1}"

    crop: np.ndarray | None = None
    pal = DEFAULT_P1_PALETTE
    if kind == "vanilla":
        bundle = get_vanilla_l4_reference_bundle(base_id)
        pal = bundle["palettes"].get(pal_key, bundle["palettes"]["p1"])
        crop = bundle["crops_by_ridx"].get(int(pentry["rom_idx"]))
    else:
        bundle = decode_custom_fighter_bundle(base_id, source_path=pdoc.get("source_path") or None)
        pal = bundle["palettes"].get(pal_key, bundle["palettes"]["p1"])
        crop = bundle["crops_by_pose_id"].get(pentry["pose_id"])

    if crop is None or crop.size == 0:
        im = Image.new("RGBA", (max(1, int(pentry["md_w"])) * scale, max(1, int(pentry["md_h"])) * scale), (0, 0, 0, 0))
    else:
        im = indexed_to_rgba(crop, pal)
        sc = max(1, min(8, int(scale)))
        if sc > 1:
            im = im.resize((im.width * sc, im.height * sc), Image.Resampling.NEAREST)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def get_pose_hd_png(pid: str, fkey: str, pose_id: str) -> bytes | None:
    pdoc = _load_fighter_pdoc(pid, fkey)
    pentry = _find_pose_entry(pdoc, pose_id)
    fp = _fighter_root_dir(pid, fkey) / "frames" / f"{pentry['pose_id']}.png"
    if not fp.is_file():
        return None
    return fp.read_bytes()


def get_portrait_reference_png(pid: str, fkey: str, *, scale: int = 8) -> bytes:
    """Decode & upscale 32x32 portrait reference live in volatile RAM."""
    kind, base_id, _ = _parse_fighter_key(fkey)
    if kind == "vanilla":
        bundle = get_vanilla_l4_reference_bundle(base_id)
        rgba = bundle["portrait_rgba"]
    else:
        pdoc = _load_fighter_pdoc(pid, fkey)
        bundle = decode_custom_fighter_bundle(base_id, source_path=pdoc.get("source_path") or None)
        rgba = bundle["portrait_rgba"]
    im = Image.fromarray(rgba, "RGBA")
    sc = max(1, min(16, int(scale)))
    if sc > 1:
        im = im.resize((im.width * sc, im.height * sc), Image.Resampling.NEAREST)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def get_portrait_hd_png(pid: str, fkey: str) -> bytes | None:
    fp = _fighter_root_dir(pid, fkey) / "portrait.png"
    return fp.read_bytes() if fp.is_file() else None


# =============================================================================
# 5. Editing & Processing HD Frames, Portraits & Stages
# =============================================================================
def _check_pose_modified(pentry: dict[str, Any]) -> bool:
    if not pentry.get("has_hd"):
        return False
    if pentry.get("hd_sha1", "") != pentry.get("base_sha1", ""):
        return True
    bc = pentry.get("base_calib")
    if isinstance(bc, dict):
        for k in ("off_x", "off_y", "draw_w", "draw_h", "flags"):
            if abs(float(pentry.get(k, 0)) - float(bc.get(k, 0))) > 1e-3:
                return True
    return False


def import_pose_hd_image(
    pid: str,
    fkey: str,
    pose_id: str,
    img_bytes: bytes,
    *,
    strip_bg: str = "none",
    defringe: bool = True,
    auto_calibrate: bool = True,
    height_scale: float = 1.0,
    foot_y_bias: float = 0.0,
    keep_existing_calib: bool = False,
    edge_inset: int = 0,
    use_ref_key: bool = True,
) -> dict[str, Any]:
    """Import/replace a single HD pose PNG with optional ref-guided white-clothing-safe keying, de-fringing & 1:1 calibration."""
    pdoc = _load_fighter_pdoc(pid, fkey)
    pentry = _find_pose_entry(pdoc, pose_id)
    im = Image.open(io.BytesIO(img_bytes)).convert("RGBA")

    if strip_bg in ("white", "green", "auto"):
        ref_im: Image.Image | None = None
        if use_ref_key:
            try:
                ref_png = get_pose_reference_png(pid, fkey, pentry["pose_id"], scale=2)
                ref_im = Image.open(io.BytesIO(ref_png)).convert("RGBA")
            except Exception:
                ref_im = None
        im = strip_background_ref_guided(
            im, ref_im,
            mode=strip_bg,
            edge_inset=max(0, int(edge_inset)),
            defringe_strength=0.72 if defringe else 0.0,
        )
    else:
        if edge_inset > 0 and im.width > edge_inset * 2 + 12 and im.height > edge_inset * 2 + 12:
            im = im.crop((edge_inset, edge_inset, im.width - edge_inset, im.height - edge_inset))
        if defringe:
            im = defringe_alpha_halo(im, strength=0.65)

    if auto_calibrate:
        im, calib = auto_calibrate_hd_pose(
            im, int(pentry["md_w"]), int(pentry["md_h"]),
            height_scale=height_scale, foot_y_bias=foot_y_bias,
        )
        if not keep_existing_calib:
            pentry["draw_w"] = calib["draw_w"]
            pentry["draw_h"] = calib["draw_h"]
            pentry["off_x"] = calib["off_x"]
            pentry["off_y"] = calib["off_y"]
            pentry["flags"] = 1
    else:
        im = trim_transparent_bbox(im)

    fringe_pct = round(check_white_fringe_ratio(im) * 100.0, 2)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    out_bytes = buf.getvalue()
    sha = _sha1_bytes(out_bytes)

    fdir = _fighter_root_dir(pid, fkey)
    (fdir / "frames").mkdir(parents=True, exist_ok=True)
    (fdir / "frames" / f"{pentry['pose_id']}.png").write_bytes(out_bytes)

    pentry["has_hd"] = True
    pentry["hd_sha1"] = sha
    pentry["hd_w"] = im.width
    pentry["hd_h"] = im.height
    pentry["white_fringe_pct"] = fringe_pct
    pentry["modified"] = _check_pose_modified(pentry)
    _save_fighter_pdoc(pid, fkey, pdoc)
    return pentry


def update_pose_calibration(pid: str, fkey: str, pose_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    """Update pose alignment (`off_x`, `off_y`, `draw_w`, `draw_h`, `flags`) or reset to imported base."""
    pdoc = _load_fighter_pdoc(pid, fkey)
    pentry = _find_pose_entry(pdoc, pose_id)
    if patch.get("reset_to_base"):
        return reset_pose_to_base(pid, fkey, pentry["pose_id"])
    for k in ("off_x", "off_y", "draw_w", "draw_h"):
        if k in patch and patch[k] is not None:
            val = float(patch[k])
            if k in ("draw_w", "draw_h"):
                val = max(4.0, min(260.0, val))
            else:
                val = max(-160.0, min(160.0, val))
            pentry[k] = round(val, 4)
    if "flags" in patch and patch["flags"] is not None:
        pentry["flags"] = int(patch["flags"]) & 0xFFFF
    pentry["modified"] = _check_pose_modified(pentry)
    _save_fighter_pdoc(pid, fkey, pdoc)
    return pentry


def reset_pose_to_base(pid: str, fkey: str, pose_id: str) -> dict[str, Any]:
    """Restore a pose's image & alignment back to its imported base pack snapshot (or delete if newly added)."""
    pdoc = _load_fighter_pdoc(pid, fkey)
    pentry = _find_pose_entry(pdoc, pose_id)
    fdir = _fighter_root_dir(pid, fkey)
    cur_f = fdir / "frames" / f"{pentry['pose_id']}.png"
    base_f = fdir / "base_frames" / f"{pentry['pose_id']}.png"
    if base_f.is_file():
        raw = base_f.read_bytes()
        cur_f.write_bytes(raw)
        im = Image.open(io.BytesIO(raw))
        sha = _sha1_bytes(raw)
        pentry["has_hd"] = True
        pentry["hd_sha1"] = sha
        pentry["base_sha1"] = sha
        pentry["hd_w"] = im.width
        pentry["hd_h"] = im.height
        bc = pentry.get("base_calib")
        if isinstance(bc, dict):
            for k in ("off_x", "off_y", "draw_w", "draw_h", "flags"):
                if k in bc:
                    pentry[k] = bc[k]
        pentry["modified"] = False
    else:
        if cur_f.is_file():
            cur_f.unlink()
        pentry["has_hd"] = False
        pentry["hd_sha1"] = ""
        pentry["hd_w"] = 0
        pentry["hd_h"] = 0
        pentry["modified"] = False
    _save_fighter_pdoc(pid, fkey, pdoc)
    return pentry


def delete_pose_hd(pid: str, fkey: str, pose_id: str) -> dict[str, Any]:
    pdoc = _load_fighter_pdoc(pid, fkey)
    pentry = _find_pose_entry(pdoc, pose_id)
    cur_f = _fighter_root_dir(pid, fkey) / "frames" / f"{pentry['pose_id']}.png"
    if cur_f.is_file():
        cur_f.unlink()
    pentry["has_hd"] = False
    pentry["hd_sha1"] = ""
    pentry["hd_w"] = 0
    pentry["hd_h"] = 0
    pentry["modified"] = False
    _save_fighter_pdoc(pid, fkey, pdoc)
    return pentry


def process_pose_image(
    pid: str,
    fkey: str,
    pose_id: str,
    op: str,
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run an image processing operation (`defringe`, `strip_white`, `strip_green`, `auto_calibrate`, `grade`, `flip_h`, `reset`) on an existing HD pose."""
    params = params or {}
    if op == "reset":
        return reset_pose_to_base(pid, fkey, pose_id)
    pdoc = _load_fighter_pdoc(pid, fkey)
    pentry = _find_pose_entry(pdoc, pose_id)
    fp = _fighter_root_dir(pid, fkey) / "frames" / f"{pentry['pose_id']}.png"
    if not fp.is_file():
        raise FileNotFoundError(f"帧 '{pose_id}' 尚未导入高清图")
    im = Image.open(fp).convert("RGBA")

    if op == "defringe":
        im = defringe_alpha_halo(im, strength=float(params.get("strength", 0.7)))
    elif op == "strip_white":
        im = strip_chroma_background(
            im, mode="white",
            thresh=int(params.get("thresh", 232)),
            soft=int(params.get("soft", 28)),
            remove_interior=bool(params.get("remove_interior", False)),
        )
    elif op == "strip_green":
        im = strip_chroma_background(im, mode="green", remove_interior=bool(params.get("remove_interior", False)))
    elif op == "auto_calibrate":
        im, calib = auto_calibrate_hd_pose(
            im, int(pentry["md_w"]), int(pentry["md_h"]),
            height_scale=float(params.get("height_scale", 1.0)),
            foot_y_bias=float(params.get("foot_y_bias", 0.0)),
        )
        pentry.update(calib)
        pentry["flags"] = 1
    elif op == "grade":
        im = grade_image(
            im,
            brightness=float(params.get("brightness", 1.0)),
            contrast=float(params.get("contrast", 1.0)),
            saturation=float(params.get("saturation", 1.0)),
            hue_shift=float(params.get("hue_shift", 0.0)),
            gamma=float(params.get("gamma", 1.0)),
        )
    elif op == "flip_h":
        im = im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    else:
        raise ValueError(f"不支持的处理操作: {op}")

    buf = io.BytesIO()
    im.save(buf, format="PNG")
    raw = buf.getvalue()
    fp.write_bytes(raw)
    pentry["hd_sha1"] = _sha1_bytes(raw)
    pentry["hd_w"] = im.width
    pentry["hd_h"] = im.height
    pentry["modified"] = _check_pose_modified(pentry)
    _save_fighter_pdoc(pid, fkey, pdoc)
    return pentry


def _analyze_pose_main_body_bbox(img: Image.Image) -> dict[str, Any]:
    """Find the full foreground bbox AND the main connected-component body bbox (ignoring detached FX sparks)."""
    rgba = img.convert("RGBA")
    w, h = rgba.size
    if w <= 0 or h <= 0:
        return {"empty": True, "has_detached_fx": False}
    # Downsample to <= 128px for fast (<1ms) connected-component analysis
    scale = min(1.0, 128.0 / float(max(w, h)))
    sw = max(1, int(round(w * scale)))
    sh = max(1, int(round(h * scale)))
    small = rgba.resize((sw, sh), Image.Resampling.BILINEAR) if scale < 1.0 else rgba
    alpha = np.array(small, dtype=np.uint8)[:, :, 3] > 28
    if not np.any(alpha):
        return {"empty": True, "has_detached_fx": False}

    ys, xs = np.where(alpha)
    full_x0, full_x1 = int(xs.min()), int(xs.max())
    full_y0, full_y1 = int(ys.min()), int(ys.max())
    full_w = max(1, full_x1 - full_x0 + 1)
    full_h = max(1, full_y1 - full_y0 + 1)

    # 8-connected BFS to isolate the largest contiguous body silhouette
    visited = np.zeros((sh, sw), dtype=bool)
    best_area = 0
    best_bbox = (full_x0, full_y0, full_x1, full_y1)
    total_area = int(alpha.sum())
    for y in range(full_y0, full_y1 + 1):
        for x in range(full_x0, full_x1 + 1):
            if not alpha[y, x] or visited[y, x]:
                continue
            q = [(y, x)]
            visited[y, x] = True
            head = 0
            bx0 = bx1 = x
            by0 = by1 = y
            while head < len(q):
                cy, cx = q[head]
                head += 1
                if cx < bx0: bx0 = cx
                if cx > bx1: bx1 = cx
                if cy < by0: by0 = cy
                if cy > by1: by1 = cy
                for ny in range(max(0, cy - 1), min(sh, cy + 2)):
                    for nx in range(max(0, cx - 1), min(sw, cx + 2)):
                        if alpha[ny, nx] and not visited[ny, nx]:
                            visited[ny, nx] = True
                            q.append((ny, nx))
            if len(q) > best_area:
                best_area = len(q)
                best_bbox = (bx0, by0, bx1, by1)

    bx0, by0, bx1, by1 = best_bbox
    body_w = max(1, bx1 - bx0 + 1)
    body_h = max(1, by1 - by0 + 1)
    h_cov = body_h / float(full_h)
    w_cov = body_w / float(full_w)
    area_cov = best_area / float(max(1, total_area))
    has_detached_fx = (h_cov < 0.84) or (w_cov < 0.80) or (area_cov < 0.82)
    return {
        "empty": False,
        "has_detached_fx": bool(has_detached_fx),
        "body_h_frac": round(body_h / float(sh), 4),
        "body_w_frac": round(body_w / float(sw), 4),
        "body_cx_frac": round(((bx0 + bx1) * 0.5) / float(sw), 4),
        "body_bottom_gap_frac": round(max(0.0, (sh - 1 - by1) / float(sh)), 4),
        "full_h_cov": round(h_cov, 3),
        "full_w_cov": round(w_cov, 3),
        "area_cov": round(area_cov, 3),
    }


def audit_fighter_vanilla_geometry(
    pid: str,
    fkey: str,
    *,
    max_px_err: float = 4.0,
    target_mode: str = "fighter_frames",
) -> dict[str, Any]:
    """Audit EVERY HD pose of a fighter against its exact native 1994 MD bbox (`md_w`, `md_h`, center & footline).

    Directly prevents the '忽大忽小 / frame-to-frame size jumping' issue where naive audit=100 misses
    per-pose scale/offset drift or detached-FX bbox shrinkage!
    """
    pdoc = _load_fighter_pdoc(pid, fkey)
    fdir = _fighter_root_dir(pid, fkey)
    checked = 0
    max_dh_err = 0.0
    max_dw_err = 0.0
    max_cx_err = 0.0
    max_foot_err = 0.0
    outliers: list[dict[str, Any]] = []
    detached_fx_poses: list[dict[str, Any]] = []

    for p in pdoc.get("poses", []):
        if not p.get("has_hd"):
            continue
        checked += 1
        md_w = max(1.0, float(p.get("md_w", 40)))
        md_h = max(1.0, float(p.get("md_h", 60)))
        draw_w = float(p.get("draw_w", md_w))
        draw_h = float(p.get("draw_h", md_h))
        off_x = float(p.get("off_x", 0.0))
        off_y = float(p.get("off_y", 0.0))

        # Effective main-body draw height/center when detached FX exist inside the PNG
        body_info = {"empty": True, "has_detached_fx": False}
        fp = fdir / "frames" / f"{p['pose_id']}.png"
        if fp.is_file():
            try:
                body_info = _analyze_pose_main_body_bbox(Image.open(fp))
            except Exception:
                pass

        use_body = (not body_info.get("empty")) and bool(body_info.get("has_detached_fx"))
        eff_h = draw_h * float(body_info["body_h_frac"]) if use_body else draw_h
        eff_cx = (off_x + draw_w * float(body_info.get("body_cx_frac", 0.5))) if use_body else (off_x + draw_w * 0.5)
        eff_foot = (off_y - draw_h * float(body_info.get("body_bottom_gap_frac", 0.0))) if use_body else off_y
        dh_err = abs(eff_h - md_h)
        dw_err = abs(draw_w - md_w)
        cx_err = abs(eff_cx - md_w * 0.5)
        foot_err = abs(eff_foot)

        max_dh_err = max(max_dh_err, dh_err)
        max_dw_err = max(max_dw_err, dw_err)
        max_cx_err = max(max_cx_err, cx_err)
        max_foot_err = max(max_foot_err, foot_err)

        if body_info.get("has_detached_fx"):
            detached_fx_poses.append({
                "pose_id": p["pose_id"],
                "rom_idx": p.get("rom_idx"),
                "full_h_cov": body_info.get("full_h_cov"),
                "full_w_cov": body_info.get("full_w_cov"),
                "area_cov": body_info.get("area_cov"),
            })

        if dh_err > max_px_err or cx_err > max_px_err or foot_err > max_px_err:
            outliers.append({
                "pose_id": p["pose_id"],
                "rom_idx": p.get("rom_idx"),
                "md_w": md_w,
                "md_h": md_h,
                "draw_w": round(draw_w, 2),
                "draw_h": round(draw_h, 2),
                "off_x": round(off_x, 2),
                "off_y": round(off_y, 2),
                "dh_err_px": round(dh_err, 2),
                "cx_err_px": round(cx_err, 2),
                "foot_err_px": round(foot_err, 2),
                "has_detached_fx": bool(body_info.get("has_detached_fx")),
            })

    outliers.sort(key=lambda x: -(max(x["dh_err_px"], x["cx_err_px"], x["foot_err_px"])))
    if checked == 0:
        if str(target_mode).lower() == "portrait_only":
            g_ok = True
            g_status = "not_applicable"
            g_reason = "仅头像目标 (portrait_only)，不要求角色动作帧全覆盖"
        else:
            g_ok = False
            g_status = "fail"
            g_reason = "尚未导入任何已校验的角色高清帧 (checked_poses=0)，零姿势角色目标不可判通过"
    else:
        g_ok = len(outliers) == 0
        g_status = "pass" if g_ok else "fail"
        g_reason = "" if g_ok else f"发现 {len(outliers)} 帧几何偏差超过 {max_px_err}px 阈值"
    return {
        "ok": g_ok,
        "status": g_status,
        "reason": g_reason,
        "target_mode": target_mode,
        "project_id": pid,
        "fighter_key": fkey,
        "checked_poses": checked,
        "pass_threshold_px": float(max_px_err),
        "max_dh_err_px": round(max_dh_err, 3),
        "max_dw_err_px": round(max_dw_err, 3),
        "max_cx_err_px": round(max_cx_err, 3),
        "max_foot_err_px": round(max_foot_err, 3),
        "outlier_count": len(outliers),
        "outliers": outliers[:40],
        "detached_fx_count": len(detached_fx_poses),
        "detached_fx_poses": detached_fx_poses[:30],
    }


def align_fighter_to_vanilla_geometry(
    pid: str,
    fkey: str,
    *,
    pose_ids: list[str] | None = None,
    height_scale: float = 1.0,
    foot_y_bias: float = 0.0,
    preserve_detached_fx_body: bool = True,
) -> dict[str, Any]:
    """Lock EVERY HD pose's `draw_w`, `draw_h`, `off_x`, `off_y` strictly to its native 1994 MD bbox geometry!

    When `preserve_detached_fx_body=True` and a pose contains detached floating FX particles, scales using
    the main-body connected component height against `md_h` (so detached sparks never shrink the character!).
    """
    pdoc = _load_fighter_pdoc(pid, fkey)
    fdir = _fighter_root_dir(pid, fkey)
    target_set = set(pose_ids) if pose_ids else None
    updated = 0
    detached_adjusted = 0

    for p in pdoc.get("poses", []):
        if not p.get("has_hd"):
            continue
        if target_set is not None and p["pose_id"] not in target_set:
            continue
        fp = fdir / "frames" / f"{p['pose_id']}.png"
        if not fp.is_file():
            continue
        im = Image.open(fp).convert("RGBA")
        pw, ph = im.size
        if pw <= 0 or ph <= 0:
            continue

        md_w = max(1.0, float(p.get("md_w", 40)))
        md_h = max(1.0, float(p.get("md_h", 60)))
        aspect = pw / float(max(1, ph))
        body_info = _analyze_pose_main_body_bbox(im) if preserve_detached_fx_body else {"has_detached_fx": False}

        if preserve_detached_fx_body and not body_info.get("empty") and body_info.get("has_detached_fx"):
            body_h_frac = max(0.35, min(1.0, float(body_info.get("body_h_frac", 1.0))))
            draw_h = (md_h * float(height_scale)) / body_h_frac
            draw_w = draw_h * aspect
            # Center the MAIN BODY horizontally on md_w/2, and anchor MAIN BODY feet to md_h!
            body_cx_px = float(body_info.get("body_cx_frac", 0.5)) * draw_w
            off_x = (md_w * 0.5) - body_cx_px
            bottom_gap_px = float(body_info.get("body_bottom_gap_frac", 0.0)) * draw_h
            off_y = float(foot_y_bias) + bottom_gap_px
            detached_adjusted += 1
        else:
            draw_h = max(8.0, md_h * float(height_scale))
            draw_w = draw_h * aspect
            if md_w > md_h * 1.25 and draw_w > md_w * 1.18:
                draw_w = md_w * float(height_scale)
                draw_h = draw_w / max(0.05, aspect)
            off_x = (md_w - draw_w) * 0.5
            off_y = float(foot_y_bias)

        p["draw_w"] = round(max(4.0, min(260.0, draw_w)), 3)
        p["draw_h"] = round(max(4.0, min(260.0, draw_h)), 3)
        p["off_x"] = round(max(-160.0, min(160.0, off_x)), 3)
        p["off_y"] = round(max(-160.0, min(160.0, off_y)), 3)
        p["flags"] = int(p.get("flags", 1)) | 1
        p["modified"] = _check_pose_modified(p)
        updated += 1

    _save_fighter_pdoc(pid, fkey, pdoc)
    post = audit_fighter_vanilla_geometry(pid, fkey)
    return {
        "ok": True,
        "project_id": pid,
        "fighter_key": fkey,
        "updated_count": updated,
        "detached_fx_adjusted": detached_adjusted,
        "post_geometry_audit": post,
    }


def batch_calibrate_fighter(
    pid: str,
    fkey: str,
    *,
    pose_ids: list[str] | None = None,
    op: str = "auto_calibrate",
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Apply calibration, fast character-wide transform (`scale_mul`/`dx`/`dy`), vanilla geometry align, de-fringe, or grading in batch."""
    params = params or {}
    if op == "align_vanilla_geometry":
        return align_fighter_to_vanilla_geometry(
            pid,
            fkey,
            pose_ids=pose_ids,
            height_scale=float(params.get("height_scale", 1.0)),
            foot_y_bias=float(params.get("foot_y_bias", 0.0)),
            preserve_detached_fx_body=bool(params.get("preserve_detached_fx_body", True)),
        )
    pdoc = _load_fighter_pdoc(pid, fkey)
    target_set = set(pose_ids) if pose_ids else None
    updated = 0

    if op == "transform":
        scale_mul = max(0.35, min(2.5, float(params.get("scale_mul", 1.0))))
        dx = float(params.get("dx", 0.0))
        dy = float(params.get("dy", 0.0))
        keep_center = bool(params.get("keep_center", True))
        for p in pdoc.get("poses", []):
            if not p.get("has_hd"):
                continue
            if target_set is not None and p["pose_id"] not in target_set:
                continue
            old_w = float(p.get("draw_w", p["md_w"]))
            old_h = float(p.get("draw_h", p["md_h"]))
            new_w = round(max(4.0, min(260.0, old_w * scale_mul)), 3)
            new_h = round(max(4.0, min(260.0, old_h * scale_mul)), 3)
            ox = float(p.get("off_x", 0.0))
            oy = float(p.get("off_y", 0.0))
            if keep_center and abs(scale_mul - 1.0) > 1e-4:
                ox -= (new_w - old_w) * 0.5
            p["draw_w"] = new_w
            p["draw_h"] = new_h
            p["off_x"] = round(max(-160.0, min(160.0, ox + dx)), 3)
            p["off_y"] = round(max(-160.0, min(160.0, oy + dy)), 3)
            p["flags"] = int(p.get("flags", 1)) | 1
            p["modified"] = _check_pose_modified(p)
            updated += 1
        _save_fighter_pdoc(pid, fkey, pdoc)
        return {
            "ok": True,
            "fighter_key": fkey,
            "op": "transform",
            "scale_mul": scale_mul,
            "dx": dx,
            "dy": dy,
            "updated_count": updated,
        }

    for p in pdoc.get("poses", []):
        if not p.get("has_hd"):
            continue
        if target_set is not None and p["pose_id"] not in target_set:
            continue
        process_pose_image(pid, fkey, p["pose_id"], op, params=params)
        updated += 1
    return {"ok": True, "fighter_key": fkey, "op": op, "updated_count": updated}


def batch_import_pose_images(
    pid: str,
    fkey: str,
    *,
    items: list[dict[str, Any]] | None = None,
    directory: str | Path | None = None,
    strip_bg: str = "none",
    defringe: bool = True,
    auto_calibrate: bool = True,
    height_scale: float = 1.0,
) -> dict[str, Any]:
    """Batch import multiple pose PNGs from an explicit item list or a local directory (matches by pose_id or rom_idx!)."""
    pdoc = _load_fighter_pdoc(pid, fkey)
    valid_by_id = {p["pose_id"].lower(): p["pose_id"] for p in pdoc.get("poses", [])}
    valid_by_ridx = {int(p["rom_idx"]): p["pose_id"] for p in pdoc.get("poses", [])}

    work: list[tuple[str, bytes]] = []
    if directory:
        dp = Path(directory)
        if not dp.is_dir():
            raise FileNotFoundError(f"批量导入目录不存在: {dp}")
        for fp in sorted(dp.iterdir(), key=lambda x: x.name.lower()):
            if fp.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
                continue
            stem = fp.stem.lower()
            matched_pid = valid_by_id.get(stem)
            if not matched_pid:
                m = re.search(r"(\d+)$", stem)
                if m and int(m.group(1)) in valid_by_ridx:
                    matched_pid = valid_by_ridx[int(m.group(1))]
            if matched_pid:
                work.append((matched_pid, fp.read_bytes()))

    if items:
        for it in items:
            raw_pid = str(it.get("pose_id") or it.get("rom_idx") or "").strip()
            matched_pid = valid_by_id.get(raw_pid.lower())
            if not matched_pid and raw_pid.isdigit() and int(raw_pid) in valid_by_ridx:
                matched_pid = valid_by_ridx[int(raw_pid)]
            if not matched_pid:
                continue
            if it.get("png_b64"):
                b64 = str(it["png_b64"]).split(",")[-1]
                raw = base64.b64decode(b64)
            elif it.get("file_path"):
                raw = Path(it["file_path"]).read_bytes()
            else:
                continue
            work.append((matched_pid, raw))

    imported: list[str] = []
    for m_pid, raw in work:
        import_pose_hd_image(
            pid, fkey, m_pid, raw,
            strip_bg=strip_bg, defringe=defringe, auto_calibrate=auto_calibrate, height_scale=height_scale,
        )
        imported.append(m_pid)
    return {"ok": True, "fighter_key": fkey, "imported_count": len(imported), "imported_poses": imported}


def import_pose_sprite_sheet(
    pid: str,
    fkey: str,
    sheet_bytes: bytes,
    *,
    cols: int = 4,
    rows: int = 4,
    pose_ids: list[str] | None = None,
    sheet_index: int | None = None,
    strip_bg: str = "auto",
    defringe: bool = True,
    auto_calibrate: bool = True,
    edge_inset: int = 6,
    use_ref_key: bool = True,
    height_scale: float = 1.0,
) -> dict[str, Any]:
    """Slice a uniform grid sprite sheet (e.g. 4x4 AI/artist output) into HD pose slots with grid-line removal & ref-guided white-safe keying!

    If `pose_ids` is empty/omitted, uses `sheet_index` (0-based, default 0) to automatically pick
    `poses[sheet_index * cols*rows : (sheet_index + 1) * cols*rows]`.
    """
    sheet = Image.open(io.BytesIO(sheet_bytes)).convert("RGBA")
    c = max(1, int(cols))
    r = max(1, int(rows))
    per_sheet = c * r
    pdoc = _load_fighter_pdoc(pid, fkey)
    all_poses = pdoc.get("poses", [])

    resolved_ids: list[str] = [str(x).strip() for x in (pose_ids or []) if str(x).strip()]
    if not resolved_ids:
        si = max(0, int(sheet_index or 0))
        chunk = all_poses[si * per_sheet : (si + 1) * per_sheet]
        resolved_ids = [p["pose_id"] for p in chunk]
        if not resolved_ids:
            raise ValueError(f"第 {si + 1} 张网格超出该角色动作总数 ({len(all_poses)} 帧)")

    cw = sheet.width / float(c)
    ch = sheet.height / float(r)
    imported: list[str] = []
    fringes: list[float] = []
    per_pose: list[dict[str, Any]] = []
    for idx, pose_id in enumerate(resolved_ids):
        if idx >= per_sheet or not pose_id:
            continue
        gx = idx % c
        gy = idx // c
        cell = sheet.crop((
            int(round(gx * cw)),
            int(round(gy * ch)),
            int(round((gx + 1) * cw)),
            int(round((gy + 1) * ch)),
        ))
        buf = io.BytesIO()
        cell.save(buf, format="PNG")
        pentry = import_pose_hd_image(
            pid, fkey, pose_id, buf.getvalue(),
            strip_bg=strip_bg,
            defringe=defringe,
            auto_calibrate=auto_calibrate,
            height_scale=height_scale,
            edge_inset=max(0, int(edge_inset)),
            use_ref_key=use_ref_key,
        )
        fr = float(pentry.get("white_fringe_pct", 0.0))
        fringes.append(fr)
        imported.append(pose_id)
        per_pose.append({
            "pose_id": pose_id,
            "hd_w": pentry.get("hd_w", 0),
            "hd_h": pentry.get("hd_h", 0),
            "white_fringe_pct": fr,
        })
    avg_fr = round(sum(fringes) / float(max(1, len(fringes))), 2)
    max_fr = round(max(fringes), 2) if fringes else 0.0
    return {
        "ok": True,
        "fighter_key": fkey,
        "cols": c,
        "rows": r,
        "sheet_index": sheet_index,
        "edge_inset": int(edge_inset),
        "use_ref_key": bool(use_ref_key),
        "imported_count": len(imported),
        "imported_poses": imported,
        "avg_white_fringe_pct": avg_fr,
        "max_white_fringe_pct": max_fr,
        "per_pose": per_pose,
    }


def export_reference_grids(
    pid: str,
    fkey: str,
    *,
    cols: int = 4,
    rows: int = 4,
    cell_size: int = 256,
    out_dir: str | Path | None = None,
    include_labels: bool = True,
    return_zip: bool = False,
) -> dict[str, Any] | tuple[bytes, dict[str, Any]]:
    """Export numbered `cols x rows` reference grids + `portrait_ref_256.png` + `grids_manifest.json`.

    Ideal for handing straight to artists or AI image-generation pipelines, then importing back 1-to-1
    with `import_pose_sprite_sheet(..., sheet_index=i)`!
    """
    pdoc = _load_fighter_pdoc(pid, fkey)
    poses = pdoc.get("poses", [])
    c = max(1, min(8, int(cols)))
    r = max(1, min(8, int(rows)))
    csz = max(96, min(512, int(cell_size)))
    per_sheet = c * r
    n_sheets = max(1, math.ceil(len(poses) / float(per_sheet)))

    files_mem: dict[str, bytes] = {}
    sheets_meta: list[dict[str, Any]] = []

    for si in range(n_sheets):
        chunk = poses[si * per_sheet : (si + 1) * per_sheet]
        canvas = Image.new("RGB", (c * csz, r * csz), (255, 255, 255))
        draw = ImageDraw.Draw(canvas)
        cell_entries: list[dict[str, Any]] = []

        for ci in range(per_sheet):
            gx = ci % c
            gy = ci // c
            x0, y0 = gx * csz, gy * csz
            # Subtle 1px outer guide frame (cleaned cleanly by edge_inset on re-import!)
            draw.rectangle([x0, y0, x0 + csz - 1, y0 + csz - 1], outline=(232, 236, 244), width=1)
            if ci >= len(chunk):
                continue
            p = chunk[ci]
            ref_png = get_pose_reference_png(pid, fkey, p["pose_id"], scale=4)
            ref_im = Image.open(io.BytesIO(ref_png)).convert("RGBA")
            pad_top = 26 if include_labels else 12
            pad_bot = 14
            pad_side = 14
            avail_w = max(16, csz - pad_side * 2)
            avail_h = max(16, csz - pad_top - pad_bot)
            sc = min(avail_w / float(max(1, ref_im.width)), avail_h / float(max(1, ref_im.height)))
            nw = max(1, int(round(ref_im.width * sc)))
            nh = max(1, int(round(ref_im.height * sc)))
            ref_rs = ref_im.resize((nw, nh), Image.Resampling.NEAREST)
            px = x0 + (csz - nw) // 2
            py = y0 + csz - pad_bot - nh  # feet aligned cleanly to cell ground baseline!
            canvas.paste(ref_rs, (px, py), ref_rs)
            if include_labels:
                lbl = f"[{si * per_sheet + ci + 1:02d}] {p['pose_id'][:18]}"
                draw.text((x0 + 8, y0 + 6), lbl, fill=(96, 108, 128))
            cell_entries.append({
                "cell_index": ci,
                "global_index": si * per_sheet + ci,
                "pose_id": p["pose_id"],
                "rom_idx": p["rom_idx"],
                "md_w": p["md_w"],
                "md_h": p["md_h"],
                "label": p.get("label", ""),
            })

        buf = io.BytesIO()
        canvas.save(buf, format="PNG")
        fname = f"sheet_{si + 1:02d}_ref.png"
        files_mem[fname] = buf.getvalue()
        sheets_meta.append({
            "sheet_index": si,
            "filename": fname,
            "cols": c,
            "rows": r,
            "width": canvas.width,
            "height": canvas.height,
            "pose_ids": [e["pose_id"] for e in cell_entries],
            "cells": cell_entries,
        })

    # Include 256x256 nearest-neighbor portrait reference
    try:
        port_png = get_portrait_reference_png(pid, fkey, scale=8)
        files_mem["portrait_ref_256.png"] = port_png
    except Exception:
        pass

    manifest = {
        "project_id": pid,
        "fighter_key": fkey,
        "total_poses": len(poses),
        "cols": c,
        "rows": r,
        "cell_size": csz,
        "sheets": sheets_meta,
    }
    files_mem["grids_manifest.json"] = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")

    saved_dir = ""
    if out_dir:
        dst = Path(out_dir)
        dst.mkdir(parents=True, exist_ok=True)
        for fn, data in files_mem.items():
            (dst / fn).write_bytes(data)
        saved_dir = str(dst.resolve())

    rep = {
        "ok": True,
        "fighter_key": fkey,
        "total_poses": len(poses),
        "sheet_count": n_sheets,
        "cols": c,
        "rows": r,
        "cell_size": csz,
        "out_dir": saved_dir,
        "sheets": [{"sheet_index": s["sheet_index"], "filename": s["filename"], "count": len(s["pose_ids"]), "pose_ids": s["pose_ids"]} for s in sheets_meta],
    }

    if return_zip:
        zbuf = io.BytesIO()
        with zipfile.ZipFile(zbuf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for fn, data in files_mem.items():
                zf.writestr(fn, data)
        return zbuf.getvalue(), rep
    return rep


def generate_alt_color_skin_fighter(
    pid: str,
    src_fkey: str,
    target_color_slot: int,
    *,
    preset: str = "kof_blue",
    hue_shift: float | None = None,
    sat_scale: float | None = None,
    val_scale: float | None = None,
    protect_skin: bool | None = None,
    protect_hair_gold: bool | None = None,
) -> dict[str, Any]:
    """One-click derive a full 2P / 3P / 4P alternate color HD skin from P1 (works for BOTH Vanilla & Custom fighters!)."""
    cs = int(target_color_slot)
    if cs not in (1, 2, 3):
        raise ValueError("target_color_slot 必须为 1 (2P), 2 (3P), 或 3 (4P)")

    kind, base_id, _ = _parse_fighter_key(src_fkey)
    src_pdoc = _load_fighter_pdoc(pid, src_fkey)
    src_fdir = _fighter_root_dir(pid, src_fkey)
    dst_fkey = make_fighter_key(kind, base_id, cs)

    # Ensure target color slot fighter exists in project
    meta = load_project_meta(pid)
    bucket = "fighters" if kind == "vanilla" else "custom_fighters"
    if dst_fkey not in meta.get(bucket, {}):
        add_fighter_to_project(
            pid, base_id,
            kind=kind,
            color_slot=cs,
            source_path=src_pdoc.get("source_path") or None,
        )

    dst_pdoc = _load_fighter_pdoc(pid, dst_fkey)
    dst_fdir = _fighter_root_dir(pid, dst_fkey)
    (dst_fdir / "frames").mkdir(parents=True, exist_ok=True)
    src_by_id = {p["pose_id"]: p for p in src_pdoc.get("poses", [])}

    generated = 0
    for dp in dst_pdoc.get("poses", []):
        sp = src_by_id.get(dp["pose_id"])
        if not sp or not sp.get("has_hd"):
            continue
        sfp = src_fdir / "frames" / f"{sp['pose_id']}.png"
        if not sfp.is_file():
            continue
        im = Image.open(sfp).convert("RGBA")
        recolored = recolor_alt_skin_image(
            im,
            preset=preset,
            hue_shift=hue_shift,
            sat_scale=sat_scale,
            val_scale=val_scale,
            protect_skin=protect_skin,
            protect_hair_gold=protect_hair_gold,
        )
        buf = io.BytesIO()
        recolored.save(buf, format="PNG")
        raw = buf.getvalue()
        (dst_fdir / "frames" / f"{dp['pose_id']}.png").write_bytes(raw)
        dp["has_hd"] = True
        dp["hd_sha1"] = _sha1_bytes(raw)
        dp["hd_w"] = recolored.width
        dp["hd_h"] = recolored.height
        for k in ("off_x", "off_y", "draw_w", "draw_h", "flags"):
            if k in sp:
                dp[k] = sp[k]
        dp["modified"] = True
        generated += 1

    _save_fighter_pdoc(pid, dst_fkey, dst_pdoc)
    return {
        "ok": True,
        "source_fighter_key": src_fkey,
        "target_fighter_key": dst_fkey,
        "color_slot": cs,
        "color_label": f"P{cs + 1}",
        "preset": preset,
        "generated_poses": generated,
    }


def get_reference_silhouette_png(slug: str = "yusuke") -> tuple[bytes, dict[str, float]]:
    """Return a clean idle reference fighter PNG + exact MD draw metrics for the on-canvas height comparison ruler!

    Prefers an installed base HD pack's idle pose (e.g. `yyh_hd_complete_v2`), cleanly falling back to
    the user's local verified ROM pixel reference if no HD pack is installed.
    """
    clean_slug = str(slug or "yusuke").strip().lower()
    if clean_slug in ("toguro_y", "younger_toguro"):
        clean_slug = "toguro"
    if clean_slug not in SLUG_TO_VANILLA:
        clean_slug = "yusuke"
    vinfo = SLUG_TO_VANILLA[clean_slug]

    # Try installed HD packs first for crisp cel-anime silhouette comparison
    if HD_PACKS_DIR.is_dir():
        for pack_d in sorted(HD_PACKS_DIR.iterdir(), key=lambda p: (0 if "complete" in p.name.lower() else 1, p.name.lower())):
            if not pack_d.is_dir():
                continue
            m_p = pack_d / "fighters" / f"{clean_slug}_l4_meta.bin"
            a_p = pack_d / "fighters" / f"{clean_slug}_l4_atlas.png"
            if m_p.is_file() and a_p.is_file():
                try:
                    parsed = parse_yl42_bytes(m_p.read_bytes())
                    poses = parsed.get("poses") or []
                    # Prefer rom_idx == 1 (standing idle) else first pose
                    pick = next((x for x in poses if int(x.get("rom_idx", 0)) == 1), poses[0] if poses else None)
                    if pick:
                        atlas = Image.open(a_p).convert("RGBA")
                        aw, ah = atlas.size
                        x0 = max(0, int(round(pick["u0"] * aw)))
                        y0 = max(0, int(round(pick["v0"] * ah)))
                        x1 = min(aw, int(round(pick["u1"] * aw)))
                        y1 = min(ah, int(round(pick["v1"] * ah)))
                        if x1 > x0 + 4 and y1 > y0 + 4:
                            crop = atlas.crop((x0, y0, x1, y1))
                            buf = io.BytesIO()
                            crop.save(buf, format="PNG")
                            return buf.getvalue(), {
                                "md_w": float(pick["md_w"]),
                                "md_h": float(pick["md_h"]),
                                "draw_w": float(pick["draw_w"]),
                                "draw_h": float(pick["draw_h"]),
                                "off_x": float(pick["off_x"]),
                                "off_y": float(pick["off_y"]),
                            }
                except Exception:
                    pass

    # Fallback: local verified ROM pixel reference
    bun = get_vanilla_l4_reference_bundle(int(vinfo["slot"]))
    ridx = 1 if 1 in bun["crops_by_ridx"] else bun["pose_order"][0]
    crop_idx = bun["crops_by_ridx"][ridx]
    im = indexed_to_rgba(crop_idx, bun["palettes"]["p1"])
    im_s = im.resize((im.width * 4, im.height * 4), Image.Resampling.NEAREST)
    buf = io.BytesIO()
    im_s.save(buf, format="PNG")
    return buf.getvalue(), {
        "md_w": float(im.width),
        "md_h": float(im.height),
        "draw_w": float(im.width),
        "draw_h": float(im.height),
        "off_x": 0.0,
        "off_y": 0.0,
    }


def export_fighter_references_to_dir(
    pid: str,
    fkey: str,
    out_dir: str | Path,
    *,
    scale: int = 4,
) -> dict[str, Any]:
    """Export 1x/4x reference PNGs + manifest JSON to a local user working folder (for Photoshop / ComfyUI pipelines).
    Strictly kept OUTSIDE the exported `.yyhpack`!"""
    pdoc = _load_fighter_pdoc(pid, fkey)
    dst = Path(out_dir)
    dst.mkdir(parents=True, exist_ok=True)
    manifest = []
    for p in pdoc.get("poses", []):
        png = get_pose_reference_png(pid, fkey, p["pose_id"], scale=scale)
        fname = f"{p['pose_id']}.png"
        (dst / fname).write_bytes(png)
        manifest.append({
            "pose_id": p["pose_id"],
            "filename": fname,
            "rom_idx": p["rom_idx"],
            "md_w": p["md_w"],
            "md_h": p["md_h"],
            "label": p.get("label", ""),
            "anim_tags": p.get("anim_tags", []),
        })
    (dst / "manifest.json").write_text(
        json.dumps({"fighter_key": fkey, "scale": scale, "poses": manifest}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return {"ok": True, "out_dir": str(dst.resolve()), "count": len(manifest)}


def import_fighter_portrait_hd(
    pid: str,
    fkey: str,
    img_bytes: bytes,
    *,
    size: int = 256,
    strip_bg: str = "none",
    defringe: bool = False,
) -> dict[str, Any]:
    """Import/replace a fighter's 256x256 RGBA HD battle portrait (works for BOTH vanilla & custom fighters!)."""
    meta = load_project_meta(pid)
    kind, base_id, cs = _parse_fighter_key(fkey)
    bucket = "fighters" if kind == "vanilla" else "custom_fighters"
    if fkey not in meta.get(bucket, {}):
        add_fighter_to_project(pid, base_id, kind=kind, color_slot=cs)
        meta = load_project_meta(pid)

    im = Image.open(io.BytesIO(img_bytes)).convert("RGBA")
    if strip_bg in ("white", "green", "auto"):
        im = strip_chroma_background(im, mode=strip_bg)
    elif defringe:
        im = defringe_alpha_halo(im, strength=0.5)
    sz = max(64, min(512, int(size)))
    # Center-crop to square before resizing so portraits never distort
    w, h = im.size
    if w != h:
        side = min(w, h)
        im = im.crop(((w - side) // 2, (h - side) // 2, (w + side) // 2, (h + side) // 2))
    im = im.resize((sz, sz), Image.Resampling.LANCZOS)

    buf = io.BytesIO()
    im.save(buf, format="PNG")
    raw = buf.getvalue()
    sha = _sha1_bytes(raw)

    fdir = _fighter_root_dir(pid, fkey)
    fdir.mkdir(parents=True, exist_ok=True)
    (fdir / "portrait.png").write_bytes(raw)

    finfo = meta[bucket][fkey]
    finfo["portrait_hd_sha1"] = sha
    finfo["portrait_modified"] = (sha != finfo.get("portrait_base_sha1", ""))
    save_project_meta(pid, meta)
    return {"ok": True, "fighter_key": fkey, "size": sz, "sha1": sha, "modified": finfo["portrait_modified"]}


def delete_fighter_portrait_hd(pid: str, fkey: str, *, reset_to_base: bool = False) -> dict[str, Any]:
    meta = load_project_meta(pid)
    kind, _, _ = _parse_fighter_key(fkey)
    bucket = "fighters" if kind == "vanilla" else "custom_fighters"
    fdir = _fighter_root_dir(pid, fkey)
    pf = fdir / "portrait.png"
    bf = fdir / "base_portrait.png"
    if reset_to_base and bf.is_file():
        raw = bf.read_bytes()
        pf.write_bytes(raw)
        sha = _sha1_bytes(raw)
        if fkey in meta.get(bucket, {}):
            meta[bucket][fkey]["portrait_hd_sha1"] = sha
            meta[bucket][fkey]["portrait_modified"] = False
    else:
        if pf.is_file():
            pf.unlink()
        if fkey in meta.get(bucket, {}):
            meta[bucket][fkey]["portrait_hd_sha1"] = ""
            meta[bucket][fkey]["portrait_modified"] = False
    save_project_meta(pid, meta)
    return {"ok": True, "fighter_key": fkey}


# =============================================================================
# 6. L3 Dual-Plane Stages (2048x1024 Plane B RGB + Plane A RGBA)
# =============================================================================
def import_stage_plane(
    pid: str,
    stage_id: int,
    plane: str,
    img_bytes: bytes,
    *,
    auto_resize: bool = True,
    make_seamless: bool = False,
    strip_white: bool = False,
    grade_gamma: float = 1.0,
) -> dict[str, Any]:
    sid = int(stage_id)
    if sid not in STAGE_ID_TO_INFO:
        raise ValueError(f"无效舞台 ID: {sid}（须为 0,2,4,6,8,10,12,14）")
    pl = plane.lower()
    if pl not in ("plane_a", "plane_b"):
        raise ValueError("plane 须为 'plane_a' 或 'plane_b'")

    im = Image.open(io.BytesIO(img_bytes))
    im = im.convert("RGBA" if pl == "plane_a" else "RGB")
    if pl == "plane_a" and strip_white:
        im = strip_chroma_background(im, mode="white")
    if auto_resize and im.size != (2048, 1024):
        im = im.resize((2048, 1024), Image.Resampling.LANCZOS)
    if make_seamless:
        im = make_seamless_horizontal(im, blend_px=40)
    if abs(grade_gamma - 1.0) > 1e-3:
        im = grade_image(im, gamma=grade_gamma)
        if pl == "plane_b":
            im = im.convert("RGB")

    buf = io.BytesIO()
    im.save(buf, format="PNG")
    raw = buf.getvalue()
    sha = _sha1_bytes(raw)

    st_dir = project_dir(pid) / "stages"
    st_dir.mkdir(parents=True, exist_ok=True)
    fname = f"stage_{sid:02d}_{pl}.png"
    (st_dir / fname).write_bytes(raw)

    meta = load_project_meta(pid)
    srec = meta.setdefault("stages", {}).setdefault(str(sid), {})
    prec = srec.setdefault(pl, {})
    prec["has_hd"] = True
    prec["hd_sha1"] = sha
    prec["modified"] = (sha != prec.get("base_sha1", ""))
    save_project_meta(pid, meta)
    return {"ok": True, "stage_id": sid, "plane": pl, "width": im.width, "height": im.height, "modified": prec["modified"]}


def process_stage_plane(pid: str, stage_id: int, plane: str, op: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    params = params or {}
    sid = int(stage_id)
    pl = plane.lower()
    st_dir = project_dir(pid) / "stages"
    fp = st_dir / f"stage_{sid:02d}_{pl}.png"
    bf = st_dir / "base" / f"stage_{sid:02d}_{pl}.png"
    meta = load_project_meta(pid)
    srec = meta.setdefault("stages", {}).setdefault(str(sid), {})

    if op == "reset":
        if bf.is_file():
            raw = bf.read_bytes()
            fp.write_bytes(raw)
            sha = _sha1_bytes(raw)
            srec[pl] = {"has_hd": True, "base_sha1": sha, "hd_sha1": sha, "modified": False}
        else:
            if fp.is_file():
                fp.unlink()
            srec.pop(pl, None)
        save_project_meta(pid, meta)
        return {"ok": True, "stage_id": sid, "plane": pl, "op": op}

    if op == "delete":
        if fp.is_file():
            fp.unlink()
        srec.pop(pl, None)
        save_project_meta(pid, meta)
        return {"ok": True, "stage_id": sid, "plane": pl, "op": op}

    if not fp.is_file():
        raise FileNotFoundError(f"舞台 {sid:02d} {pl} 尚未上传图片")
    im = Image.open(fp)
    im = im.convert("RGBA" if pl == "plane_a" else "RGB")
    if op == "seamless":
        im = make_seamless_horizontal(im, blend_px=int(params.get("blend_px", 44)))
    elif op == "strip_white" and pl == "plane_a":
        im = strip_chroma_background(im, mode="white", remove_interior=bool(params.get("remove_interior", False)))
    elif op == "grade":
        im = grade_image(
            im,
            brightness=float(params.get("brightness", 1.0)),
            contrast=float(params.get("contrast", 1.0)),
            saturation=float(params.get("saturation", 1.0)),
            hue_shift=float(params.get("hue_shift", 0.0)),
            gamma=float(params.get("gamma", 1.0)),
        )
        if pl == "plane_b":
            im = im.convert("RGB")
    else:
        raise ValueError(f"不支持的舞台处理操作: {op}")

    buf = io.BytesIO()
    im.save(buf, format="PNG")
    raw = buf.getvalue()
    fp.write_bytes(raw)
    sha = _sha1_bytes(raw)
    prec = srec.setdefault(pl, {})
    prec["has_hd"] = True
    prec["hd_sha1"] = sha
    prec["modified"] = (sha != prec.get("base_sha1", ""))
    save_project_meta(pid, meta)
    return {"ok": True, "stage_id": sid, "plane": pl, "op": op, "modified": prec["modified"]}


def get_stage_plane_png(pid: str, stage_id: int, plane: str) -> bytes | None:
    fp = project_dir(pid) / "stages" / f"stage_{int(stage_id):02d}_{plane.lower()}.png"
    return fp.read_bytes() if fp.is_file() else None


def render_stage_guide_png(stage_id: int) -> bytes:
    """Render a zero-asset 1024x512 architectural safe-zone blueprint guide for stage authors."""
    W, H = 1024, 512
    im = Image.new("RGBA", (W, H), (14, 19, 34, 255))
    dr = ImageDraw.Draw(im)
    for x in range(0, W, 64):
        col = (40, 56, 92, 255) if (x % 256) else (76, 114, 180, 255)
        dr.line([(x, 0), (x, H)], fill=col, width=1)
    for y in range(0, H, 64):
        dr.line([(0, y), (W, y)], fill=(36, 48, 78, 255), width=1)
    # HUD top safe band (top 96px in 1024h -> 48px here)
    dr.rectangle([0, 0, W, 52], fill=(239, 68, 68, 45))
    # Back-lane & Front-lane floor guide lines
    dr.line([(0, 396), (W, 396)], fill=(56, 189, 248, 200), width=2)
    dr.line([(0, 446), (W, 446)], fill=(52, 211, 153, 220), width=2)
    # Seam boundary markers at x=0 and x=W-1
    dr.line([(2, 0), (2, H)], fill=(245, 158, 11, 220), width=3)
    dr.line([(W - 3, 0), (W - 3, H)], fill=(245, 158, 11, 220), width=3)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


# =============================================================================
# 7. Contact Sheet Renderer (Human & Multimodal AI Agent Visual Verification!)
# =============================================================================
def render_fighter_contact_sheet(
    pid: str,
    fkey: str,
    *,
    cols: int = 8,
    cell_w: int = 148,
    cell_h: int = 168,
    only_modified: bool = False,
) -> bytes:
    """Render a crisp visual contact sheet of a fighter's poses (showing HD frames + pixel refs for unedited slots)."""
    pdoc = _load_fighter_pdoc(pid, fkey)
    poses = pdoc.get("poses", [])
    if only_modified:
        poses = [p for p in poses if p.get("modified")]
    if not poses:
        im = Image.new("RGB", (480, 120), (16, 20, 34))
        dr = ImageDraw.Draw(im)
        dr.text((20, 48), f"{fkey}: No poses to display", fill=(180, 195, 220))
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        return buf.getvalue()

    c = max(1, min(16, int(cols)))
    rows = math.ceil(len(poses) / c)
    header_h = 44
    sheet = Image.new("RGB", (c * cell_w, header_h + rows * cell_h), (12, 16, 28))
    dr = ImageDraw.Draw(sheet)
    hd_cnt = sum(1 for p in poses if p.get("has_hd"))
    mod_cnt = sum(1 for p in poses if p.get("modified"))
    dr.text(
        (14, 14),
        f"YYH HD STUDIO | {fkey} | Poses={len(poses)} | HD={hd_cnt} | Modified={mod_cnt}",
        fill=(147, 197, 253),
    )

    fdir = _fighter_root_dir(pid, fkey)
    for idx, p in enumerate(poses):
        gx = idx % c
        gy = idx // c
        x0 = gx * cell_w
        y0 = header_h + gy * cell_h
        bg = (22, 30, 50) if p.get("has_hd") else (18, 20, 32)
        border = (16, 185, 129) if p.get("modified") else ((59, 130, 246) if p.get("has_hd") else (52, 60, 86))
        dr.rectangle([x0 + 3, y0 + 3, x0 + cell_w - 4, y0 + cell_h - 4], fill=bg, outline=border, width=2)

        fp = fdir / "frames" / f"{p['pose_id']}.png"
        sprite: Image.Image | None = None
        if fp.is_file():
            try:
                sprite = Image.open(fp).convert("RGBA")
            except Exception:
                sprite = None
        if sprite is None:
            try:
                ref_png = get_pose_reference_png(pid, fkey, p["pose_id"], scale=2)
                sprite = Image.open(io.BytesIO(ref_png)).convert("RGBA")
            except Exception:
                sprite = None
        if sprite is not None and sprite.width > 0 and sprite.height > 0:
            max_w = cell_w - 18
            max_h = cell_h - 42
            sc = min(max_w / float(sprite.width), max_h / float(sprite.height))
            nw = max(1, int(round(sprite.width * sc)))
            nh = max(1, int(round(sprite.height * sc)))
            rs = sprite.resize((nw, nh), Image.Resampling.LANCZOS)
            px = x0 + (cell_w - nw) // 2
            py = y0 + cell_h - 32 - nh
            sheet.paste(rs, (px, py), rs)

        tag = "MOD" if p.get("modified") else ("HD" if p.get("has_hd") else "REF")
        tcol = (52, 211, 153) if tag == "MOD" else ((96, 165, 250) if tag == "HD" else (148, 163, 184))
        dr.text((x0 + 8, y0 + 6), f"#{p['rom_idx']:03d} [{tag}]", fill=tcol)
        dr.text((x0 + 8, y0 + cell_h - 24), f"{p['pose_id'][:15]}", fill=(203, 213, 225))

    buf = io.BytesIO()
    sheet.save(buf, format="PNG")
    return buf.getvalue()


# =============================================================================
# 8. 5-Dimension Quality Audit (0..100 Gate for Humans & AI Agents)
# =============================================================================
def audit_project(
    pid: str,
    *,
    geometry_max_px_err: float = 4.0,
    target_mode: str = "auto",
) -> dict[str, Any]:
    """Compute BOTH the 5-dimension pack score AND the independent specialized geometry_audit (HD01).

    Key guarantees:
      - `score` and `geometry_audit` are cleanly separated so a high total score NEVER hides geometry outliers.
      - Detached-FX poses use the same main-body bbox calculation as `align_fighter_to_vanilla_geometry`,
        eliminating the false 100 -> 92 score drop after geometry alignment.
      - A fighter-frame target with 0 checked poses fails `geometry_audit` (`ok=False, status='fail'`).
      - A portrait-only target (`target_mode='portrait_only'` or auto-detected portrait-only pack) does NOT
        force full fighter frame coverage (`geometry_audit.status='not_applicable'`).
    """
    meta = load_project_meta(pid)
    pd = project_dir(pid)
    hard_errors: list[str] = []
    warnings: list[str] = []

    total_poses = 0
    hd_poses = 0
    mod_poses = 0
    portrait_count = 0
    fringe_samples: list[float] = []
    bad_fringe_frames: list[str] = []
    scale_outliers: list[str] = []
    foot_outliers: list[str] = []
    atlas_est_ok = True
    total_assets = 0

    portrait_checks: list[dict[str, Any]] = []
    all_fkeys = list(meta.get("fighters", {}).keys()) + list(meta.get("custom_fighters", {}).keys())
    for fkey in all_fkeys:
        fdir = _fighter_root_dir(pid, fkey)
        pj = fdir / "poses.json"
        if (fdir / "portrait.png").is_file():
            total_assets += 1
            portrait_count += 1
            pim = Image.open(fdir / "portrait.png").convert("RGBA")
            p_issues: list[str] = []
            if pim.width != pim.height:
                w_msg = f"{fkey} 头像非正方形 ({pim.width}x{pim.height})"
                warnings.append(w_msg)
                p_issues.append(w_msg)
            if pim.width < 128 or pim.height < 128:
                w_msg = f"{fkey} 头像分辨率偏低 ({pim.width}x{pim.height}，推荐 256x256)"
                warnings.append(w_msg)
                p_issues.append(w_msg)
            p_arr = np.asarray(pim)
            if int(np.count_nonzero(p_arr[..., 3] > 16)) < 32:
                e_msg = f"{fkey} 头像几乎全透明，请导入有效头像图"
                hard_errors.append(e_msg)
                p_issues.append(e_msg)
            portrait_checks.append({
                "fighter_key": fkey,
                "width": pim.width,
                "height": pim.height,
                "ok": len(p_issues) == 0,
                "issues": p_issues,
            })
        if not pj.is_file():
            continue
        pdoc = json.loads(pj.read_text(encoding="utf-8"))
        poses = pdoc.get("poses", [])
        total_poses += len(poses)
        area_sum = 0
        for p in poses:
            if not p.get("has_hd"):
                continue
            hd_poses += 1
            total_assets += 1
            if p.get("modified"):
                mod_poses += 1
            fp = fdir / "frames" / f"{p['pose_id']}.png"
            if not fp.is_file():
                hard_errors.append(f"{fkey}/{p['pose_id']} 标记有高清图但文件丢失")
                continue
            md_w = max(1.0, float(p.get("md_w", 40)))
            md_h = max(1.0, float(p.get("md_h", 60)))
            dw = float(p.get("draw_w", md_w))
            dh = float(p.get("draw_h", md_h))
            off_x = float(p.get("off_x", 0.0))
            off_y = float(p.get("off_y", 0.0))
            # Match main-body detached-FX adjustment so aligned detached-FX poses aren't falsely penalized!
            body_info = {"empty": True, "has_detached_fx": False}
            try:
                with Image.open(fp) as fim:
                    body_info = _analyze_pose_main_body_bbox(fim)
            except Exception:
                pass
            use_body = (not body_info.get("empty")) and bool(body_info.get("has_detached_fx"))
            eff_h = dh * float(body_info["body_h_frac"]) if use_body else dh
            eff_cx = (off_x + dw * float(body_info.get("body_cx_frac", 0.5))) if use_body else (off_x + dw * 0.5)
            eff_foot = (off_y - dh * float(body_info.get("body_bottom_gap_frac", 0.0))) if use_body else off_y

            ratio_h = eff_h / md_h
            cx_err = abs(eff_cx - md_w * 0.5)
            if ratio_h < 0.78 or ratio_h > 1.28:
                scale_outliers.append(f"{fkey}/{p['pose_id']} (h_ratio={ratio_h:.2f})")
            if abs(eff_foot) > 8.0 or cx_err > 8.0:
                foot_outliers.append(f"{fkey}/{p['pose_id']} (foot={eff_foot:.1f}, cx_err={cx_err:.1f})")
            area_sum += int(p.get("hd_w", 200)) * int(p.get("hd_h", 260))
            if len(fringe_samples) < 40:
                try:
                    fr = check_white_fringe_ratio(Image.open(fp))
                    fringe_samples.append(fr)
                    if fr > 0.14:
                        bad_fringe_frames.append(f"{fkey}/{p['pose_id']} ({fr * 100:.0f}%)")
                except Exception:
                    pass
        if area_sum > 4096 * 8192 * 0.9:
            atlas_est_ok = False
            warnings.append(f"{fkey} 预估图集面积偏大，打包时将自动等比缩放至 GPU 安全尺寸")

    # Stage checks
    stage_ok_cnt = 0
    stage_planes = 0
    for st in STAGES_CATALOG:
        sid = st["stage_id"]
        for pl in ("plane_b", "plane_a"):
            fp = pd / "stages" / f"stage_{sid:02d}_{pl}.png"
            if fp.is_file():
                total_assets += 1
                stage_planes += 1
                im = Image.open(fp)
                if im.size != (2048, 1024):
                    warnings.append(f"Stage {sid:02d} {pl} 分辨率为 {im.width}x{im.height}（推荐 2048x1024）")
                else:
                    stage_ok_cnt += 1

    if total_assets == 0:
        hard_errors.append("工程中尚未包含任何高清资源（至少需 1 张角色帧、头像或舞台图层）。")

    eff_target_mode = str(target_mode or "auto").lower()
    if eff_target_mode == "auto":
        if hd_poses == 0 and portrait_count > 0 and stage_planes == 0:
            eff_target_mode = "portrait_only"
        elif hd_poses == 0 and stage_planes > 0 and not all_fkeys:
            eff_target_mode = "stage_only"
        else:
            eff_target_mode = "fighter_frames"

    # Independent per-fighter specialized geometry audit (HD01)
    geom_fighters: dict[str, Any] = {}
    geom_total_checked = 0
    geom_all_outliers: list[dict[str, Any]] = []
    geom_all_ok = True
    geom_any_applicable = False
    for fkey in all_fkeys:
        if not (_fighter_root_dir(pid, fkey) / "poses.json").is_file():
            continue
        f_mode = "portrait_only" if eff_target_mode == "portrait_only" else "fighter_frames"
        grep = audit_fighter_vanilla_geometry(pid, fkey, max_px_err=geometry_max_px_err, target_mode=f_mode)
        geom_fighters[fkey] = grep
        geom_total_checked += int(grep.get("checked_poses", 0))
        if grep.get("status") != "not_applicable":
            geom_any_applicable = True
            if not grep.get("ok"):
                geom_all_ok = False
        for o in grep.get("outliers") or []:
            geom_all_outliers.append({"fighter_key": fkey, **o})

    if not geom_any_applicable:
        geom_status = "not_applicable"
        geom_ok = True
    elif total_assets == 0 or (eff_target_mode == "fighter_frames" and hd_poses == 0):
        geom_status = "no_frames"
        geom_ok = False
    else:
        geom_ok = geom_all_ok and (geom_total_checked > 0)
        geom_status = "pass" if geom_ok else "fail"

    # Find first idle pose ID for actionable first-step navigation (S03)
    first_fighter_key = all_fkeys[0] if all_fkeys else ""
    first_idle_pose_id = ""
    if first_fighter_key:
        pj0 = _fighter_root_dir(pid, first_fighter_key) / "poses.json"
        if pj0.is_file():
            try:
                p_list0 = json.loads(pj0.read_text(encoding="utf-8")).get("poses") or []
                idle_p = next((p for p in p_list0 if "idle" in str(p.get("anim_label", "")).lower() or "待机" in str(p.get("anim_label", "")) or int(p.get("rom_idx", 999)) in (0, 1)), None)
                first_idle_pose_id = str((idle_p or (p_list0[0] if p_list0 else {})).get("pose_id") or "")
            except Exception:
                pass

    geometry_audit = {
        "ok": geom_ok,
        "status": geom_status,
        "target_mode": eff_target_mode,
        "pass_threshold_px": float(geometry_max_px_err),
        "checked_poses": geom_total_checked,
        "outlier_count": len(geom_all_outliers),
        "outliers": geom_all_outliers[:40],
        "fighters": geom_fighters,
        "message": (
            f"尚无可检查的角色高清帧（已制作 {hd_poses}/{total_poses} 帧 · 等待第一张样图）"
            if geom_status == "no_frames"
            else (
                "纯头像/舞台模式无需检查角色动作几何"
                if geom_status == "not_applicable"
                else (
                    f"已检查 {geom_total_checked} 帧，全部符合 ±{geometry_max_px_err}px 原版几何对齐"
                    if geom_ok
                    else f"在已检查的 {geom_total_checked} 帧中发现 {len(geom_all_outliers)} 帧超过 ±{geometry_max_px_err}px 几何阈值"
                )
            )
        ),
    }
    if geom_status == "fail" and geom_all_outliers:
        warnings.append(
            f"独立几何检查发现 {len(geom_all_outliers)} 帧超过 ±{geometry_max_px_err}px 阈值（请执行对齐原版几何并复核）"
        )

    # S03: Zero-asset project MUST NEVER show a misleading 80/100 B score or "all checks passed"!
    if total_assets == 0:
        return {
            "ok": False,
            "status": "not_started",
            "score_applicable": False,
            "score_ok": False,
            "geometry_ok": False,
            "exportable": False,
            "partial_exportable": False,
            "full_set_complete": False,
            "score": 0,
            "display_score": None,
            "grade": "--",
            "target_mode": eff_target_mode,
            "coverage_summary": f"0/{total_poses}" if total_poses > 0 else "0/0",
            "hard_errors": hard_errors,
            "warnings": warnings,
            "geometry_audit": geometry_audit,
            "portrait_checks": portrait_checks,
            "next_step": {
                "action": "import_first_idle_pose",
                "fighter_key": first_fighter_key,
                "pose_id": first_idle_pose_id,
                "label": "定位待机帧并导入第一张样图",
            },
            "dimensions": {
                "coverage": None,
                "alignment": None,
                "alpha_cleanliness": None,
                "gpu_budget": None,
                "compliance": None,
            },
            "stats": {
                "total_assets": 0,
                "total_poses": total_poses,
                "hd_poses": 0,
                "portrait_count": 0,
                "modified_poses": 0,
                "avg_white_fringe_pct": 0.0,
            },
        }

    # 5-Dimension scoring (20 pts each = 100) for projects with >= 1 imported asset
    # 1. Coverage
    if eff_target_mode == "portrait_only":
        dim_cov = 20 if portrait_count > 0 else 0
    elif total_poses > 0:
        cov_ratio = hd_poses / float(total_poses)
        dim_cov = int(round(20.0 * min(1.0, cov_ratio if hd_poses > 0 else 0.0)))
        if hd_poses == 0 and total_assets > 0:
            dim_cov = 18  # Stage-only pack
    else:
        dim_cov = 20 if total_assets > 0 else 0

    # 2. Alignment & Foot Baseline
    dim_align = 20
    if scale_outliers:
        dim_align -= min(10, len(scale_outliers) * 2)
        warnings.append(f"{len(scale_outliers)} 帧高度缩放偏离原版比例: {', '.join(scale_outliers[:4])}")
    if foot_outliers:
        dim_align -= min(10, len(foot_outliers) * 2)
        warnings.append(f"{len(foot_outliers)} 帧脚底偏移超过 8px: {', '.join(foot_outliers[:4])}")

    # 3. Alpha / Zero White Fringe
    avg_fringe = (sum(fringe_samples) / len(fringe_samples)) if fringe_samples else 0.0
    dim_alpha = max(0, int(round(20.0 * max(0.0, 1.0 - avg_fringe * 4.5))))
    if bad_fringe_frames:
        warnings.append(f"检测到白边残留帧: {', '.join(bad_fringe_frames[:4])}（可用一键去白边修复）")

    # 4. GPU Budget & Resolution
    dim_gpu = 20 if atlas_est_ok else 14
    if any("分辨率" in w for w in warnings):
        dim_gpu -= 4

    # 5. Compliance & Metadata
    dim_comp = 20
    if not meta.get("name_zh") and not meta.get("name_en"):
        dim_comp -= 5
        warnings.append("未填写扩展包名称")

    score = max(0, min(100, dim_cov + dim_align + dim_alpha + dim_gpu + dim_comp))
    grade = "S" if score >= 95 else ("A" if score >= 85 else ("B" if score >= 70 else "C"))
    score_ok = len(hard_errors) == 0 and score >= 70
    is_partial_sample = bool(eff_target_mode == "fighter_frames" and total_poses > 0 and 0 < hd_poses < total_poses)
    full_set_complete = bool(
        (eff_target_mode == "portrait_only" and portrait_count > 0)
        or (eff_target_mode == "stage_only" and stage_planes > 0)
        or (total_poses > 0 and hd_poses >= total_poses)
    )
    overall_ok = bool(len(hard_errors) == 0 and geom_ok)
    audit_status = "partial_sample" if (is_partial_sample and overall_ok) else ("pass" if overall_ok else "fail")

    return {
        "ok": overall_ok,
        "status": audit_status,
        "score_applicable": True,
        "score_ok": score_ok,
        "geometry_ok": geom_ok,
        "exportable": len(hard_errors) == 0,
        "partial_exportable": bool(is_partial_sample and len(hard_errors) == 0),
        "full_set_complete": full_set_complete,
        "score": score,
        "display_score": score,
        "grade": grade,
        "target_mode": eff_target_mode,
        "coverage_summary": (
            f"头像 {portrait_count} 张"
            if eff_target_mode == "portrait_only"
            else (f"{hd_poses}/{total_poses}" if total_poses > 0 else f"{total_assets} 项")
        ),
        "hard_errors": hard_errors,
        "warnings": warnings,
        "geometry_audit": geometry_audit,
        "portrait_checks": portrait_checks,
        "next_step": {
            "action": "continue_poses" if is_partial_sample else "ready",
            "fighter_key": first_fighter_key,
            "pose_id": first_idle_pose_id,
            "label": f"已制作 {hd_poses}/{total_poses} 帧，可预览或继续补齐其余动作帧" if is_partial_sample else "当前范围质检通过",
        },
        "dimensions": {
            "coverage": dim_cov,
            "alignment": dim_align,
            "alpha_cleanliness": dim_alpha,
            "gpu_budget": dim_gpu,
            "compliance": dim_comp,
        },
        "stats": {
            "total_assets": total_assets,
            "total_poses": total_poses,
            "hd_poses": hd_poses,
            "portrait_count": portrait_count,
            "modified_poses": mod_poses,
            "avg_white_fringe_pct": round(avg_fringe * 100.0, 2),
        },
    }


def create_hd_snapshot(pid: str, label: str = "", source: str = "manual") -> dict[str, Any]:
    pd = project_dir(pid)
    meta = load_project_meta(pid)
    rev_state = _sync_hd_revision(pd, meta)
    rel_paths = ["project.json"] + _list_hd_tracked_rel_paths(pd)
    return create_project_snapshot(
        pd,
        revision=rev_state["revision"],
        content_hash=rev_state["content_hash"],
        tracked_rel_paths=rel_paths,
        label=label,
        source=source,
    )


def list_hd_snapshots(pid: str) -> list[dict[str, Any]]:
    pd = project_dir(pid)
    load_project_meta(pid)
    return list_project_snapshots(pd)


def restore_hd_snapshot(pid: str, snapshot_id: str) -> dict[str, Any]:
    pd = project_dir(pid)
    meta = load_project_meta(pid)
    cur_rev = _sync_hd_revision(pd, meta)
    cur_paths = ["project.json"] + _list_hd_tracked_rel_paths(pd)
    res = restore_project_snapshot(
        pd,
        snapshot_id,
        current_tracked_paths=cur_paths,
        current_revision=cur_rev["revision"],
        current_hash=cur_rev["content_hash"],
    )
    new_meta = load_project_meta(pid)
    new_rev = _sync_hd_revision(pd, new_meta, force_bump=True)
    return {
        "ok": True,
        "project_id": pid,
        "revision": new_rev["revision"],
        "restored_from": res["restored_from"],
        "backup_snapshot": res.get("backup_snapshot"),
    }


def get_hd_review(pid: str) -> dict[str, Any]:
    pd = project_dir(pid)
    load_project_meta(pid)
    return load_project_review(pd)


def update_hd_review(pid: str, patch: dict[str, Any]) -> dict[str, Any]:
    pd = project_dir(pid)
    load_project_meta(pid)
    cur = load_project_review(pd)
    for k in ("status", "approved_items", "feedback_history", "last_agent_summary"):
        if k in patch:
            cur[k] = patch[k]
    if "add_feedback" in patch and isinstance(patch["add_feedback"], dict):
        fb = dict(patch["add_feedback"])
        fb.setdefault("created_at", _now_str())
        fb.setdefault("revision", _sync_hd_revision(pd)["revision"])
        cur.setdefault("feedback_history", []).append(fb)
        if fb.get("verdict") in ("approved", "needs_changes"):
            cur["status"] = fb["verdict"]
    return save_project_review(pd, cur)


def get_project_diff(pid: str) -> dict[str, Any]:
    """Return granular diff of all added/modified items relative to imported base pack (powers Patch Pack export!)."""
    meta = load_project_meta(pid)
    fighters_diff: list[dict[str, Any]] = []
    for bucket, kind in (("fighters", "vanilla"), ("custom_fighters", "custom")):
        for fkey, finfo in meta.get(bucket, {}).items():
            fdir = _fighter_root_dir(pid, fkey)
            pj = fdir / "poses.json"
            mod_list: list[str] = []
            if pj.is_file():
                pdoc = json.loads(pj.read_text(encoding="utf-8"))
                mod_list = [p["pose_id"] for p in pdoc.get("poses", []) if p.get("has_hd") and p.get("modified")]
            port_mod = bool(finfo.get("portrait_modified", False)) and (fdir / "portrait.png").is_file()
            if mod_list or port_mod:
                fighters_diff.append({
                    "fighter_key": fkey,
                    "kind": kind,
                    "name_zh": finfo.get("name_zh", fkey),
                    "modified_poses": mod_list,
                    "modified_poses_cnt": len(mod_list),
                    "portrait_modified": port_mod,
                })

    stages_diff: list[dict[str, Any]] = []
    for st in STAGES_CATALOG:
        sid = st["stage_id"]
        srec = meta.get("stages", {}).get(str(sid), {})
        b_mod = bool(srec.get("plane_b", {}).get("modified", False))
        a_mod = bool(srec.get("plane_a", {}).get("modified", False))
        if b_mod or a_mod:
            stages_diff.append({
                "stage_id": sid,
                "name_zh": st["name_zh"],
                "plane_b_modified": b_mod,
                "plane_a_modified": a_mod,
            })

    return {
        "base_pack_id": meta.get("base_pack_id", ""),
        "base_priority": int(meta.get("base_priority", 0)),
        "fighters": fighters_diff,
        "stages": stages_diff,
        "has_changes": bool(fighters_diff or stages_diff),
    }


# =============================================================================
# 9. Compiler: Build Pack Directory, Export `.yyhpack`, Install, & Live Playtest!
# =============================================================================
def build_pack_to_dir(
    pid: str,
    out_dir: str | Path,
    *,
    mode: str = "full",
) -> dict[str, Any]:
    """Compile the HD Studio project into a ready-to-load `hd_packs/` folder (Full OR Incremental Patch!)."""
    meta = load_project_meta(pid)
    pd = project_dir(pid)
    dst = Path(out_dir)
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True, exist_ok=True)
    patch_only = (mode.lower() == "patch")

    layers: set[str] = set()
    built_stages = 0
    built_portraits = 0
    built_vanilla_fighters = 0
    built_custom_fighters = 0
    built_poses_total = 0

    # 1. Stages
    for st in STAGES_CATALOG:
        sid = st["stage_id"]
        srec = meta.get("stages", {}).get(str(sid), {})
        for pl in ("plane_b", "plane_a"):
            sf = pd / "stages" / f"stage_{sid:02d}_{pl}.png"
            if not sf.is_file():
                continue
            if patch_only and not srec.get(pl, {}).get("modified", False):
                continue
            (dst / "stages").mkdir(exist_ok=True)
            shutil.copy2(sf, dst / "stages" / sf.name)
            layers.add("stages")
            built_stages += 1

    # 2. Vanilla Fighters (`fighters/<slug>[_p2]_l4_atlas.png` + `*_l4_meta.bin`) & Portraits (`portraits/portrait_XX.png`)
    for fkey, finfo in meta.get("fighters", {}).items():
        _, slug, cs = _parse_fighter_key(fkey)
        fdir = _fighter_root_dir(pid, fkey)

        # Portrait (1P slot maps to portrait_01..11.png)
        pf = fdir / "portrait.png"
        if cs == 0 and pf.is_file():
            if (not patch_only) or finfo.get("portrait_modified", False):
                (dst / "portraits").mkdir(exist_ok=True)
                port_id = int(SLUG_TO_VANILLA[slug]["portrait_id"])
                shutil.copy2(pf, dst / "portraits" / f"portrait_{port_id:02d}.png")
                layers.add("portraits")
                built_portraits += 1

        # L4 Fighter Atlas + YL42
        pj = fdir / "poses.json"
        if not pj.is_file():
            continue
        pdoc = json.loads(pj.read_text(encoding="utf-8"))
        selected = [
            p for p in pdoc.get("poses", [])
            if p.get("has_hd") and (not patch_only or p.get("modified"))
        ]
        if not selected:
            continue
        atlas_items: list[tuple[str, Image.Image]] = []
        valid_poses: list[dict[str, Any]] = []
        for p in selected:
            fp = fdir / "frames" / f"{p['pose_id']}.png"
            if fp.is_file():
                atlas_items.append((p["pose_id"], Image.open(fp).convert("RGBA")))
                valid_poses.append(p)
        if not atlas_items:
            continue

        atlas_img, rects = pack_atlas_shelf(atlas_items, max_width=4096, padding=2)
        aw, ah = atlas_img.size
        yl42_poses: list[dict[str, Any]] = []
        for p in valid_poses:
            x0, y0, x1, y1 = rects[p["pose_id"]]
            rindices = p.get("rom_indices") or [p["rom_idx"]]
            for ridx in rindices:
                yl42_poses.append({
                    "hash_r": p["hash_r"],
                    "hash_l": p["hash_l"],
                    "rom_idx": int(ridx),
                    "md_w": int(p["md_w"]),
                    "md_h": int(p["md_h"]),
                    "flags": int(p.get("flags", 1)),
                    "u0": x0 / float(aw), "v0": y0 / float(ah),
                    "u1": x1 / float(aw), "v1": y1 / float(ah),
                    "off_x": float(p["off_x"]), "off_y": float(p["off_y"]),
                    "draw_w": float(p["draw_w"]), "draw_h": float(p["draw_h"]),
                })
        (dst / "fighters").mkdir(exist_ok=True)
        stem = slug if cs == 0 else f"{slug}_p{cs + 1}"
        atlas_img.save(dst / "fighters" / f"{stem}_l4_atlas.png", format="PNG", optimize=True)
        meta_bytes = serialize_yl42_bytes(
            int(pdoc["char_bank"]), yl42_poses, aw, ah, color_slot=cs
        )
        (dst / "fighters" / f"{stem}_l4_meta.bin").write_bytes(meta_bytes)
        layers.add("fighters")
        built_vanilla_fighters += 1
        built_poses_total += len(yl42_poses)

    # 3. Custom `.yyhchar` Fighters (`custom_fighters/<mod_id>/l4_atlas.png`, `l4_meta.bin`, `portrait.png`)
    for fkey, finfo in meta.get("custom_fighters", {}).items():
        _, mod_id, cs = _parse_fighter_key(fkey)
        fdir = _fighter_root_dir(pid, fkey)
        cf_out = dst / "custom_fighters" / mod_id

        pf = fdir / "portrait.png"
        if cs == 0 and pf.is_file():
            if (not patch_only) or finfo.get("portrait_modified", False):
                cf_out.mkdir(parents=True, exist_ok=True)
                shutil.copy2(pf, cf_out / "portrait.png")
                layers.add("custom_fighters")
                built_portraits += 1

        pj = fdir / "poses.json"
        if not pj.is_file():
            continue
        pdoc = json.loads(pj.read_text(encoding="utf-8"))
        selected = [
            p for p in pdoc.get("poses", [])
            if p.get("has_hd") and (not patch_only or p.get("modified"))
        ]
        if not selected:
            continue
        atlas_items = []
        valid_poses = []
        for p in selected:
            fp = fdir / "frames" / f"{p['pose_id']}.png"
            if fp.is_file():
                atlas_items.append((p["pose_id"], Image.open(fp).convert("RGBA")))
                valid_poses.append(p)
        if not atlas_items:
            continue

        atlas_img, rects = pack_atlas_shelf(atlas_items, max_width=4096, padding=2)
        aw, ah = atlas_img.size
        yl42_poses = []
        for p in valid_poses:
            x0, y0, x1, y1 = rects[p["pose_id"]]
            rindices = p.get("rom_indices") or [p["rom_idx"]]
            for ridx in rindices:
                yl42_poses.append({
                    "hash_r": p["hash_r"],
                    "hash_l": p["hash_l"],
                    "rom_idx": int(ridx),
                    "md_w": int(p["md_w"]),
                    "md_h": int(p["md_h"]),
                    "flags": int(p.get("flags", 1)),
                    "u0": x0 / float(aw), "v0": y0 / float(ah),
                    "u1": x1 / float(aw), "v1": y1 / float(ah),
                    "off_x": float(p["off_x"]), "off_y": float(p["off_y"]),
                    "draw_w": float(p["draw_w"]), "draw_h": float(p["draw_h"]),
                })
        cf_out.mkdir(parents=True, exist_ok=True)
        prefix = "" if cs == 0 else f"p{cs + 1}_"
        atlas_img.save(cf_out / f"{prefix}l4_atlas.png", format="PNG", optimize=True)
        meta_bytes = serialize_yl42_bytes(
            CUSTOM_CHAR_BANK_SENTINEL, yl42_poses, aw, ah, color_slot=cs
        )
        (cf_out / f"{prefix}l4_meta.bin").write_bytes(meta_bytes)
        layers.add("custom_fighters")
        built_custom_fighters += 1
        built_poses_total += len(yl42_poses)

    if not layers:
        raise ValueError(
            "增量补丁模式下没有检测到任何已修改的资源（请先修改至少 1 帧/头像/舞台，或切换为完整包导出）！"
            if patch_only else "工程中没有任何已导入的高清资源可供打包！"
        )

    eff_id = f"{meta['id']}_patch" if patch_only else meta["id"]
    eff_prio = int(meta.get("priority", 100))
    if patch_only and meta.get("base_priority"):
        eff_prio = max(eff_prio, int(meta["base_priority"]) + 25)

    pack_json = {
        "id": eff_id,
        "name": (meta.get("name_en") or meta.get("name") or eff_id) + (" [Patch]" if patch_only else ""),
        "name_en": (meta.get("name_en") or meta.get("name") or eff_id) + (" [Patch]" if patch_only else ""),
        "name_zh": (meta.get("name_zh") or meta.get("name") or eff_id) + (" [增量补丁]" if patch_only else ""),
        "version": meta.get("version", "1.0.0"),
        "author": meta.get("author", "Community"),
        "description": meta.get("description_en") or meta.get("description_zh") or "",
        "description_en": meta.get("description_en") or meta.get("description_zh") or "",
        "description_zh": meta.get("description_zh") or meta.get("description_en") or "",
        "priority": eff_prio,
        "layers": sorted(layers),
        "export_mode": "patch" if patch_only else "full",
        "base_pack_id": meta.get("base_pack_id", ""),
        "created_by": "YYH HD Studio v1.0",
    }
    (dst / "pack.json").write_text(json.dumps(pack_json, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "ok": True,
        "pack_id": eff_id,
        "mode": "patch" if patch_only else "full",
        "priority": eff_prio,
        "out_dir": str(dst.resolve()),
        "layers": sorted(layers),
        "stage_planes": built_stages,
        "portraits": built_portraits,
        "vanilla_fighters": built_vanilla_fighters,
        "custom_fighters": built_custom_fighters,
        "total_pose_entries": built_poses_total,
    }


def export_yyhpack_bytes(pid: str, *, mode: str = "full") -> tuple[bytes, dict[str, Any]]:
    """Build and zip a clean, compliant `.yyhpack` archive in memory (ZERO ROM bytes!)."""
    tmp = Path(tempfile.mkdtemp(prefix=f"yyh_hd_export_{pid}_"))
    try:
        rep = build_pack_to_dir(pid, tmp, mode=mode)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for f in sorted(tmp.rglob("*")):
                if f.is_file():
                    zf.write(f, f.relative_to(tmp).as_posix())
        raw = buf.getvalue()
        rep["archive_bytes"] = len(raw)
        rep["sha256"] = hashlib.sha256(raw).hexdigest()
        return raw, rep
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def install_project_to_launcher(pid: str, *, mode: str = "full", enable: bool = False) -> dict[str, Any]:
    """Compile & install the HD Pack straight into `hd_packs/<pack_id>/`; activation in `user_settings.json` is explicit."""
    meta = load_project_meta(pid)
    eff_id = sanitize_id(f"{meta['id']}_patch" if mode == "patch" else meta["id"])
    dst = get_hd_packs_dir() / eff_id
    rep = build_pack_to_dir(pid, dst, mode=mode)
    rep["installed"] = True
    rep["installed_dir"] = str(dst.resolve())
    rep["activated"] = False
    rep["status"] = "installed"

    if enable:
        settings_path = get_user_settings_path()
        settings: dict[str, Any] = {}
        if settings_path.is_file():
            try:
                settings = json.loads(settings_path.read_text(encoding="utf-8"))
            except Exception:
                settings = {}
        en = [str(x) for x in settings.get("enabled_hd_packs", []) if str(x).strip()]
        if eff_id not in en:
            en.insert(0, eff_id)
        order = [str(x) for x in settings.get("hd_pack_order", []) if str(x).strip() and str(x) != eff_id]
        order.insert(0, eff_id)
        settings["enabled_hd_packs"] = en
        settings["hd_pack_order"] = order
        try:
            atomic_write_json(settings_path, settings)
            rep["activated"] = True
            rep["enabled_in_launcher"] = True
        except Exception as exc:
            rep["activated"] = False
            rep["enabled_in_launcher"] = False
            rep["status"] = "copied_not_activated"
            rep["activation_error"] = str(exc)
    else:
        rep["enabled_in_launcher"] = False
    return rep


def _build_playtest_input_bytes(action_preset: str = "idle", headless_frames: int = 0) -> bytes:
    """Build exact 2-port little-endian retro pad input bytes for `yyh_hd.dll` headless verification.

    Note: In 1v1 direct-build matches, the '始め' (FIGHT!) round intro lasts ~295 frames.
    Action presets automatically wait 315 frames so player controls are 100% live before firing!
    """
    B, A, D, R = 1 << 0, 1 << 1, 1 << 5, 1 << 7
    act = str(action_preset or "idle").strip().lower()
    if act == "idle":
        n = max(45, int(headless_frames or 80))
        p1_frames = [0] * n
    elif act == "attack":
        p1_frames = [0] * 315 + [R] * 26 + [A, A, A, A, A] + [0] * 4
    elif act == "special_a":
        p1_frames = [0] * 315 + [D, D, D | R, D | R, R, R, R | A, R | A, A] + [0] * 18
    elif act == "special_b":
        p1_frames = [0] * 315 + [D, D, D | R, D | R, R, R, R | B, R | B, B] + [0] * 20
    elif act == "special_dd_b":
        p1_frames = [0] * 315 + [R] * 14 + [D, D, 0, 0, D, D, D | B, B, B] + [0] * 20
    else:
        n = max(45, int(headless_frames or 80))
        p1_frames = [0] * n

    buf = bytearray()
    for m1 in p1_frames:
        buf.extend(int(m1).to_bytes(2, "little"))
        buf.extend((0).to_bytes(2, "little"))
    return bytes(buf)


def _get_enabled_launcher_pack_dirs(exclude_ids: set[str] | None = None) -> list[Path]:
    """Read currently enabled HD packs from `user_settings.json` (honoring `enabled_hd_packs` & `hd_pack_order`)."""
    excl = {x.lower() for x in (exclude_ids or set())}
    out: list[Path] = []
    packs_dir = get_hd_packs_dir()
    if not packs_dir.is_dir():
        return out
    settings_path = get_user_settings_path()
    try:
        settings = json.loads(settings_path.read_text(encoding="utf-8")) if settings_path.is_file() else {}
    except Exception:
        settings = {}
    en_raw = settings.get("enabled_hd_packs")
    en_set = {str(x).lower() for x in en_raw} if isinstance(en_raw, list) else None
    disabled = {str(x).lower() for x in (settings.get("disabled_hd_packs") or [])}
    order = [str(x) for x in (settings.get("hd_pack_order") or [])]
    seen: set[str] = set()
    ordered_names = list(order)
    for d in sorted(packs_dir.iterdir(), key=lambda p: p.name.lower()):
        if d.is_dir() and d.name not in ordered_names:
            ordered_names.append(d.name)
    for nm in ordered_names:
        lo = nm.lower()
        if lo in excl or lo in disabled or lo in seen or nm.startswith((".", "_")):
            continue
        if en_set is not None and lo not in en_set:
            continue
        p = packs_dir / nm
        if p.is_dir() and (p / "pack.json").is_file():
            out.append(p.resolve())
            seen.add(lo)
    return out


def launch_hd_playtest(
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
    """Launch real `yyh_hd.dll` with this HD Studio project live-mounted (stacked on enabled Launcher packs!).

    Supports BOTH Vanilla & Custom `.yyhchar` fighters, opponent selection, and combat action presets
    (`idle`, `attack`, `special_a`, `special_b`, `special_dd_b`) that auto-skip the ~295f round intro!
    """
    if not HD_DLL.exists():
        raise FileNotFoundError(f"未找到高清引擎 DLL: {HD_DLL}")
    rom_info = verify_official_rom()
    meta = load_project_meta(pid)

    stage_dir = Path(tempfile.gettempdir()) / f"yyh_hd_studio_playtest_{sanitize_id(pid)}"
    stage_dir.mkdir(parents=True, exist_ok=True)
    pack_dir = stage_dir / "pack"
    rep = build_pack_to_dir(pid, pack_dir, mode=mode)

    pack_dirs: list[Path] = [pack_dir.resolve()]
    # Stack explicit base_pack_id first, then any other enabled Launcher HD packs underneath (excluding self)!
    self_ids = {sanitize_id(pid), str(meta.get("id") or ""), str(rep.get("pack_id") or "")}
    base_id = str(meta.get("base_pack_id") or "").strip()
    if base_id and base_id.lower() not in {x.lower() for x in self_ids} and (HD_PACKS_DIR / base_id).is_dir():
        pack_dirs.append((HD_PACKS_DIR / base_id).resolve())
        self_ids.add(base_id)
    if stack_launcher_packs:
        for lp in _get_enabled_launcher_pack_dirs(exclude_ids=self_ids):
            if lp not in pack_dirs:
                pack_dirs.append(lp)

    # Determine P1 & P2 fighters + optional in-RAM .yyhpatch for custom `.yyhchar` fighter!
    opp_clean = str(opponent_slug or "").strip().lower()
    if opp_clean in ("toguro_y", "younger_toguro"):
        opp_clean = "toguro"
    p2_rom_idx = int(SLUG_TO_VANILLA[opp_clean]["rom_idx"]) if opp_clean in SLUG_TO_VANILLA else 11
    p1_rom_idx = 4  # Default Yusuke
    patch_path: Path | None = None
    mod_id_map: dict[int, str] = {}
    mod_name_map: dict[int, str] = {}

    if fighter_key:
        kind, base_id_f, _ = _parse_fighter_key(fighter_key)
        if kind == "vanilla" and base_id_f in SLUG_TO_VANILLA:
            p1_rom_idx = int(SLUG_TO_VANILLA[base_id_f]["rom_idx"])
            if p2_rom_idx == p1_rom_idx:
                p2_rom_idx = 4 if p1_rom_idx != 4 else 11
        else:
            # Custom fighter: mount on a non-colliding borrowed slot (prefer slot 7 Itsuki, else slot 6 Jin)
            # so Yusuke (slot 3), Hiei (slot 4), and Younger Toguro (slot 10) stay 100% intact as opponents!
            borrow_slot = 7 if p2_rom_idx != ROM_FIGHTER_SLOTS[7]["rom_idx"] else 6
            patch_path = stage_dir / f"{base_id_f}.yyhpatch"
            pdoc = _load_fighter_pdoc(pid, fighter_key)
            src_p = Path(pdoc.get("source_path") or "")
            if src_p.is_file() and src_p.suffix.lower() == ".yyhchar":
                _, mrep = build_runtime_mod_patch_from_yyhchar(
                    src_p, target_slot=borrow_slot, out_patch_path=patch_path, base_rom_path=rom_info["path"]
                )
            elif (CHAR_MODS_DIR / f"{base_id_f}.yyhchar").is_file():
                _, mrep = build_runtime_mod_patch_from_yyhchar(
                    CHAR_MODS_DIR / f"{base_id_f}.yyhchar", target_slot=borrow_slot, out_patch_path=patch_path, base_rom_path=rom_info["path"]
                )
            elif (CHAR_STUDIO_PROJECTS_DIR / base_id_f / "project.json").is_file():
                _, mrep = build_runtime_mod_patch_from_project(
                    base_id_f, target_slot=borrow_slot, out_patch_path=patch_path, base_rom_path=rom_info["path"]
                )
            else:
                raise FileNotFoundError(f"找不到自定义角色源文件 '{base_id_f}'，无法挂载内存补丁进行试玩")
            slot0 = int(mrep.get("target_slot", borrow_slot))
            p1_rom_idx = ROM_FIGHTER_SLOTS[slot0]["rom_idx"]
            if p2_rom_idx == p1_rom_idx:
                p2_rom_idx = 4
            mod_id_map[p1_rom_idx] = base_id_f
            mod_name_map[p1_rom_idx] = str(pdoc.get("kanji") or pdoc.get("name_zh") or base_id_f)[:6]

    # Build clean launch config for `yyh_hd.dll`
    hd_packs_str = ";".join(str(p) for p in pack_dirs)
    args_list: list[str] = ["yyh_hd", "--rom", str(rom_info["path"]), "--hd-packs", hd_packs_str]
    if patch_path is not None:
        args_list.extend(["--mod-patch", str(patch_path)])
    for ms, mid_v in mod_id_map.items():
        args_list.extend(["--mod-id", f"{ms}={mid_v}"])
    if inspector:
        args_list.append("--hd-inspector")

    # Headless OpenGL 3.3 verification screenshot
    if headless_shot_out is not None or headless_frames > 0 or str(action_preset or "idle").lower() != "idle":
        act_tag = sanitize_id(action_preset or "idle", default="idle")
        shot_p = Path(headless_shot_out) if headless_shot_out else (stage_dir / "hd_preview.png")
        shot_p.parent.mkdir(parents=True, exist_ok=True)
        rep_bin = stage_dir / f"verify_{act_tag}.bin"
        rep_bin.write_bytes(_build_playtest_input_bytes(action_preset, headless_frames=headless_frames))
        ver_json = stage_dir / f"verify_{act_tag}.json"
        cfg_p = stage_dir / f"playtest_{act_tag}.cfg"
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
            f"test_shot_out={shot_p.resolve()}",
            "ai_p1=0",
            "ai_p2=0",
            "sound_on=0",
            "chromeless=1",
            "zoom=3",
            f"s0={p1_rom_idx}",
            "s1=0",
            "s2=0",
            f"s3={p2_rom_idx}",
            f"stage={int(stage_id)}",
            f"hd_packs={hd_packs_str}",
        ]
        if patch_path is not None:
            cfg_lines.append(f"mod_patch={patch_path.resolve()}")
        for ms, mnm in mod_name_map.items():
            cfg_lines.append(f"mod_name_{ms}={mnm}")
        for ms, mid_v in mod_id_map.items():
            cfg_lines.append(f"mod_id_{ms}={mid_v}")
        cfg_p.write_text("\n".join(cfg_lines) + "\n", encoding="utf-8")

        cli_args = ["yyh_hd", "--ai-cfg", str(cfg_p)]
        if inspector:
            cli_args.append("--hd-inspector")
        helper = _make_dll_runner_script(cli_args)
        res = subprocess.run([sys.executable, "-c", helper], cwd=str(REPO_DIR), capture_output=True, text=True, timeout=60)
        verify_data: dict[str, Any] = {}
        if ver_json.is_file():
            try:
                verify_data = json.loads(ver_json.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {
            "ok": res.returncode == 0 and shot_p.is_file(),
            "returncode": res.returncode,
            "action_preset": act_tag,
            "screenshot": str(shot_p.resolve()) if shot_p.is_file() else "",
            "stacked_packs": [p.name for p in pack_dirs],
            "verify": verify_data,
            "stdout": res.stdout[-2000:],
            "stderr": res.stderr[-1000:],
            "build_report": rep,
        }

    # Interactive live window launch (non-blocking, explicit visible SW_SHOWNORMAL + pythonw!)
    helper = _make_dll_runner_script(args_list)
    py_cur = Path(sys.executable)
    host_py = str(py_cur.with_name("pythonw.exe")) if (sys.platform == "win32" and py_cur.with_name("pythonw.exe").is_file()) else str(py_cur)
    popen_kw: dict[str, Any] = {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
    if sys.platform == "win32":
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 1  # SW_SHOWNORMAL
        popen_kw["startupinfo"] = si
    proc = subprocess.Popen(
        [host_py, "-c", helper],
        cwd=str(REPO_DIR),
        **popen_kw,
    )
    return {
        "ok": True,
        "pid": proc.pid,
        "pack_dirs": [str(p) for p in pack_dirs],
        "stacked_packs": [p.name for p in pack_dirs],
        "p1_rom_idx": p1_rom_idx,
        "p2_rom_idx": p2_rom_idx,
        "custom_mod_bound": mod_id_map,
        "build_report": rep,
        "hotkeys": "F7=开关L4 · Ctrl+F7=热重载高清包 · Ctrl+F8=帧探针HUD · F12=无损截图",
    }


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
