# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""YYH Character Studio Project Workspace, Original Demo Seeder, Validation, Visual Render & .yyhchar I/O.

100% IP-clean and standalone (ZERO dependency on third-party anime assets!).
Each character project lives in `character_studio/projects/<project_id>/`:
  - character.json     : Profile, 4P CRAM palettes, slot->frame mapping, animations, 181 hitboxes, parametric skills
  - frames/<name>.npy  : 112x112 4-bit indexed sprite frames (0..15)
  - portrait.npy       : 32x32 4-bit indexed HUD portrait
  - kanji.npy          : 32x16 4-bit indexed HUD nameplate
  - voice_bank.bin     : Optional 32 KB Z80 PCM voice/SFX bank
  - build/             : Local compiled ROM & build manifest (never packed into .yyhchar)
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
import shutil
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    Image = ImageDraw = ImageFont = None  # type: ignore[assignment]


def _load_ui_font(size: int = 12) -> ImageFont.ImageFont:
    for fp in (
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/Helvetica.ttc",
    ):
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                pass
    return ImageFont.load_default()

from .demo_generator import (
    CANGFENG_P1_PALETTE,
    generate_cangfeng_assets,
)
from .fx_builder import (
    FX_SPEC_BY_KEY,
    FX_SPRITE_SPECS,
    FX_STYLE_IDS,
    default_fx_config,
    generate_fx_sprite,
    import_png_to_fx_canvas,
    normalize_fx_config,
)
from .m68k_parametric import (
    default_skills_config,
    detect_skill_command_conflicts,
    normalize_skills_commands,
)
from .md_vdp import (
    CANVAS_CENTER_X,
    CANVAS_GROUND_Y,
    CANVAS_H,
    CANVAS_W,
    MAX_BANK_TILES,
    MAX_TILES_HARD,
    MAX_TILES_SAFE,
    analyze_frame_vdp,
    generate_alt_palettes,
    import_png_to_112_canvas,
    indexed_to_rgba,
    measure_keyed_foreground_bbox,
    render_kanji_nameplate_32x16,
    rgba_to_indexed_exact_or_nearest,
    snap_palette,
)
from .quality_tools import (
    VANILLA_PHYSIQUE_RULERS,
    audit_project_quality,
    autofit_project_hitboxes_data,
    normalize_project_frames_dict,
    scale_all_frames_data,
    transform_indexed_frame,
)
from .treasure_tables import (
    ANIM_CATALOG,
    ANIM_META_BY_ID,
    parse_animation_table,
    parse_fighter_hitbox_table,
)
from .storage_core import (
    RevisionConflictError,
    atomic_write_bytes,
    atomic_write_json,
    create_project_snapshot,
    list_project_snapshots,
    load_acceptance_history,
    load_cached_revision_config,
    load_latest_acceptance_report,
    load_project_review,
    project_write_lock,
    restore_project_snapshot,
    save_project_review,
    sync_project_revision,
    three_way_merge,
)
from .voice_bank import (
    MAX_BANK_BYTES as VOICE_MAX_BANK_BYTES,
    TARGET_SR as VOICE_TARGET_SR,
    VOICE_SLOTS,
    compile_custom_voice_subset,
    compile_project_voice_bank,
    decode_audio_bytes_to_mono_f32,
    decode_dpcm_4bit,
    default_voices_config,
    encode_mono_f32_to_wav_bytes,
    preview_slot_wav_bytes,
    synthesize_original_slot_wav,
)

STUDIO_DIR = Path(__file__).resolve().parent
REPO_DIR = STUDIO_DIR.parent
_DEFAULT_PROJECTS_DIR = STUDIO_DIR / "projects"
PROJECTS_DIR = _DEFAULT_PROJECTS_DIR
DEFAULT_ROM_PATH = REPO_DIR / "roms" / "YuYuHakusho_MakyouToitsusen_Japan.md"
DEFAULT_P1_PALETTE = CANGFENG_P1_PALETTE


def get_projects_dir() -> Path:
    """Resolve active projects root (honors monkeypatched PROJECTS_DIR or YYH_CHAR_PROJECTS_DIR env var)."""
    if PROJECTS_DIR != _DEFAULT_PROJECTS_DIR:
        return Path(PROJECTS_DIR)
    env_p = os.environ.get("YYH_CHAR_PROJECTS_DIR", "").strip()
    if env_p:
        return Path(env_p)
    return _DEFAULT_PROJECTS_DIR


def sanitize_project_id(raw: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_\-]+", "_", (raw or "").strip().lower()).strip("_")
    return slug[:32] or f"char_{int(time.time()) % 100000}"


def project_dir(pid: str) -> Path:
    return get_projects_dir() / sanitize_project_id(pid)


def _save_npy_atomic(path: Path, arr: np.ndarray) -> None:
    bio = io.BytesIO()
    np.save(bio, np.asarray(arr, dtype=np.uint8))
    atomic_write_bytes(path, bio.getvalue())


def _list_character_asset_rel_paths(pdir: Path, data: dict[str, Any] | None = None) -> list[str]:
    """List relative paths of exported project assets (strictly excluding build/, .studio_meta/, timestamps)."""
    is_van = bool(data and data.get("project_kind") == "vanilla_mod")
    rels: list[str] = []
    if not is_van:
        fdir = pdir / "frames"
        if fdir.is_dir():
            for fp in sorted(fdir.glob("*.npy")):
                rels.append(f"frames/{fp.name}")
        for single in ("portrait.npy", "kanji.npy"):
            if (pdir / single).is_file():
                rels.append(single)
    fxdir = pdir / "fx_frames"
    if fxdir.is_dir():
        for fp in sorted(fxdir.glob("*.npy")):
            rels.append(f"fx_frames/{fp.name}")
    vdir = pdir / "voices"
    if vdir.is_dir():
        for fp in sorted(vdir.glob("*.wav")):
            rels.append(f"voices/{fp.name}")
    return rels


def get_project_revision(pid: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
    pdir = project_dir(pid)
    cfg = data if data is not None else load_project_json(pid)
    rels = _list_character_asset_rel_paths(pdir, cfg)
    return sync_project_revision(pdir, cfg, rels)


def resolve_base_rom(custom_path: str | None = None) -> Path:
    if custom_path:
        p = Path(custom_path)
        if p.exists():
            return p
    us = REPO_DIR / "user_settings.json"
    if us.exists():
        try:
            d = json.loads(us.read_text(encoding="utf-8"))
            rp = d.get("rom_path") or d.get("last_rom")
            if rp and Path(rp).exists():
                return Path(rp)
        except Exception:
            pass
    if DEFAULT_ROM_PATH.exists():
        return DEFAULT_ROM_PATH
    roms_dir = REPO_DIR / "roms"
    if roms_dir.exists():
        for ext in ("*.md", "*.bin", "*.gen"):
            hits = sorted(roms_dir.glob(ext))
            if hits:
                return hits[0]
    raise FileNotFoundError("未找到原版《幽游白书：魔强统一战》MD ROM，请先在 roms/ 目录放入合法日版 ROM。")


def save_frame_npy(pid: str, frame_name: str, arr: np.ndarray) -> None:
    pdir = project_dir(pid)
    with project_write_lock(pdir):
        fdir = pdir / "frames"
        fdir.mkdir(parents=True, exist_ok=True)
        _save_npy_atomic(fdir / f"{frame_name}.npy", np.asarray(arr, dtype=np.uint8))
        if (pdir / "character.json").is_file():
            try:
                cfg = load_project_json(pid)
                sync_project_revision(pdir, cfg, _list_character_asset_rel_paths(pdir, cfg))
            except Exception:
                pass


def load_frame_npy(pid: str, frame_name: str) -> np.ndarray:
    fp = project_dir(pid) / "frames" / f"{frame_name}.npy"
    if fp.exists():
        arr = np.load(fp)
        if arr.shape != (CANVAS_H, CANVAS_W):
            out = np.zeros((CANVAS_H, CANVAS_W), dtype=np.uint8)
            h, w = min(CANVAS_H, arr.shape[0]), min(CANVAS_W, arr.shape[1])
            out[:h, :w] = arr[:h, :w]
            return out
        return arr.astype(np.uint8)
    # Zero-disk-storage Vanilla Mod virtual frames: decode live in RAM from player's official ROM!
    from .vanilla_decoder import get_vanilla_fighter_bundle, is_vanilla_frame_name
    if is_vanilla_frame_name(frame_name):
        try:
            data = load_project_json(pid)
            if data.get("project_kind") == "vanilla_mod" and data.get("vanilla_slot") is not None:
                vb = get_vanilla_fighter_bundle(int(data["vanilla_slot"]))
                v_arr = vb["frames"].get(frame_name)
                if v_arr is not None:
                    return v_arr.copy()
        except Exception:
            pass
    return np.zeros((CANVAS_H, CANVAS_W), dtype=np.uint8)


def load_project_portrait_and_kanji(pid: str, data: dict[str, Any] | None = None) -> tuple[np.ndarray | None, np.ndarray | None]:
    """Load 32x32 portrait & 32x16 kanji arrays (disk `.npy` for original chars; in-RAM ROM decode for vanilla_mod)."""
    pdir = project_dir(pid)
    proj = data if data is not None else load_project_json(pid)
    port = np.load(pdir / "portrait.npy").astype(np.uint8) if (pdir / "portrait.npy").exists() else None
    kanji = np.load(pdir / "kanji.npy").astype(np.uint8) if (pdir / "kanji.npy").exists() else None
    if proj.get("project_kind") == "vanilla_mod" and proj.get("vanilla_slot") is not None:
        from .vanilla_decoder import get_vanilla_fighter_bundle
        try:
            vb = get_vanilla_fighter_bundle(int(proj["vanilla_slot"]))
            if port is None:
                port = vb["portrait"]
            if kanji is None:
                kanji = vb["kanji"]
        except Exception:
            pass
    return port, kanji


def delete_frame_npy(pid: str, frame_name: str) -> bool:
    fp = project_dir(pid) / "frames" / f"{frame_name}.npy"
    if fp.exists():
        fp.unlink()
        return True
    return False


def frame_to_png_b64(arr: np.ndarray, pal: list[list[int]]) -> str:
    im = indexed_to_rgba(arr, pal)
    bio = io.BytesIO()
    im.save(bio, format="PNG")
    return "data:image/png;base64," + base64.b64encode(bio.getvalue()).decode("ascii")


def save_project_json(
    pid: str,
    data: dict[str, Any],
    *,
    base_revision: str | None = None,
    base_data: dict[str, Any] | None = None,
    force_bump: bool = False,
) -> dict[str, Any]:
    """Atomically persist `character.json` under cross-process lock, supporting revisioned 3-way merge."""
    pdir = project_dir(pid)
    with project_write_lock(pdir):
        pdir.mkdir(parents=True, exist_ok=True)
        jp = pdir / "character.json"
        to_write = dict(data)
        merged_flag = False

        if base_revision and jp.is_file():
            current = load_project_json(pid)
            cur_rev_info = sync_project_revision(pdir, current, _list_character_asset_rel_paths(pdir, current))
            cur_rev = cur_rev_info["revision"]
            if cur_rev != base_revision:
                resolved_base = base_data if isinstance(base_data, dict) else load_cached_revision_config(pdir, base_revision)
                if resolved_base is None:
                    raise RevisionConflictError(
                        f"工程版本已变更为 {cur_rev}（客户端基线 {base_revision} 不可合并），请刷新后重试。",
                        current_revision=cur_rev,
                        base_revision=base_revision,
                        conflicts=[],
                        server_project=current,
                        reason="stale_revision_reload_required",
                    )
                merged, conflicts = three_way_merge(resolved_base, to_write, current)
                if conflicts:
                    raise RevisionConflictError(
                        f"检测到 {len(conflicts)} 处同字段并发冲突（服务端 {cur_rev} vs 本地基线 {base_revision}）",
                        current_revision=cur_rev,
                        base_revision=base_revision,
                        conflicts=conflicts,
                        server_project=current,
                        reason="field_conflict",
                    )
                to_write = merged
                merged_flag = True

        # Strip any internal/derived revision keys from exported JSON
        for k_int in ("revision", "revision_seq", "content_hash"):
            to_write.pop(k_int, None)
        if "skills" in to_write:
            to_write["skills"] = normalize_skills_commands(to_write.get("skills"))
        if "fx_config" in to_write:
            to_write["fx_config"] = normalize_fx_config(to_write.get("fx_config"))
        to_write["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        atomic_write_json(jp, to_write, indent=2)
        rev_info = sync_project_revision(
            pdir,
            to_write,
            _list_character_asset_rel_paths(pdir, to_write),
            force_bump=force_bump,
        )
        # Keep caller's dict updated in-place for backwards compatibility
        data.clear()
        data.update(to_write)
        return {
            "revision": rev_info["revision"],
            "content_hash": rev_info["content_hash"],
            "updated_at": to_write["updated_at"],
            "merged": merged_flag,
        }


def update_project_transactional(
    pid: str,
    mutator,
    *,
    base_revision: str | None = None,
    base_data: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run a read-modify-write transaction on `pid` strictly inside `project_write_lock`."""
    pdir = project_dir(pid)
    with project_write_lock(pdir):
        cur = load_project_json(pid)
        mutator(cur)
        rev_meta = save_project_json(pid, cur, base_revision=base_revision, base_data=base_data)
        return cur, rev_meta


def create_char_snapshot(pid: str, label: str = "手动快照", note: str = "", source: str = "manual") -> dict[str, Any]:
    pdir = project_dir(pid)
    cfg = load_project_json(pid)
    rels = _list_character_asset_rel_paths(pdir, cfg)
    rev_info = sync_project_revision(pdir, cfg, rels)
    src = str(source or "manual").strip() or "manual"
    if src == "before_agent":
        for existing in list_project_snapshots(pdir):
            if existing.get("source") == "before_agent" and existing.get("revision") == rev_info["revision"]:
                return existing
    return create_project_snapshot(
        pdir,
        label=label,
        revision=rev_info["revision"],
        config_rel_path="character.json",
        asset_rel_paths=rels,
        note=note,
        source=src,
    )


def create_round_baseline_snapshot(pid: str, *, label: str = "本轮基准快照", note: str = "") -> dict[str, Any]:
    """Freeze (or reuse an intact same-revision) immutable round-baseline snapshot under `.studio_meta/snapshots/`.

    Guarantees an independently verifiable, replayable snapshot for the round start version BEFORE edits.
    """
    from .storage_core import load_snapshot_record
    pdir = project_dir(pid)
    with project_write_lock(pdir):
        cfg = load_project_json(pid)
        rels = _list_character_asset_rel_paths(pdir, cfg)
        rev_info = sync_project_revision(pdir, cfg, rels)
        cur_rev = rev_info["revision"]
        cur_hash = rev_info["content_hash"]
        for existing in list_project_snapshots(pdir):
            if existing.get("source") == "round_baseline" and existing.get("revision") == cur_rev:
                rec, snap_cfg, err = load_snapshot_record(pdir, str(existing.get("snapshot_id") or ""))
                if err is None and isinstance(rec, dict) and isinstance(snap_cfg, dict):
                    return {**existing, "content_hash": cur_hash}
        snap = create_project_snapshot(
            pdir,
            label=label,
            revision=cur_rev,
            config_rel_path="character.json",
            asset_rel_paths=rels,
            note=note,
            source="round_baseline",
        )
        return {**snap, "content_hash": cur_hash}


# =============================================================================
# Round 5: Dereferenced Animation Content Diff & Field-Level Whitelist Engine
# =============================================================================
_FIELD_LABELS_ZH: dict[str, str] = {
    "attack_hdr.damage": "配置伤害",
    "attack_hdr.chip_stun": "削血/眩晕",
    "attack_hdr.hit_prop": "命中属性",
    "attack_hdr.hit_flag": "命中标志",
    "attack_boxes": "攻击框",
    "guard_boxes": "防御框",
    "hurtboxes": "受击框",
    "pushbox": "挤推框",
    "meta_slot": "精灵槽",
    "dur": "关键帧时长",
    "dx": "水平位移 (dx)",
    "dy": "垂直位移 (dy)",
    "b2": "关键帧控制字节 (b2)",
    "b3": "关键帧控制字节 (b3)",
    "b4": "关键帧控制字节 (b4)",
    "keyframe_count": "关键帧数量",
}

_PHASE_LABELS_ZH: dict[str, str] = {
    "startup": "起手",
    "active": "有效帧",
    "recovery": "收招",
    "neutral": "帧",
}


def _canon_box(b: Any) -> dict[str, int] | None:
    if not isinstance(b, dict):
        return None
    return {
        "x1": int(b.get("x1", 0)),
        "y1": int(b.get("y1", 0)),
        "x2": int(b.get("x2", 0)),
        "y2": int(b.get("y2", 0)),
    }


def _canon_box_list(boxes: Any) -> list[dict[str, int]]:
    if not isinstance(boxes, list):
        return []
    out = []
    for b in boxes:
        cb = _canon_box(b)
        if cb is not None:
            out.append(cb)
    return out


def _canon_attack_hdr(hdr: Any) -> dict[str, Any]:
    if not isinstance(hdr, dict):
        return {}
    out: dict[str, Any] = {}
    for k, v in hdr.items():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            out[str(k)] = int(v)
        else:
            out[str(k)] = v
    return out


def _deref_hb(hbs: list[Any], slot_idx: int) -> dict[str, Any]:
    if not isinstance(hbs, list) or slot_idx < 0 or slot_idx >= len(hbs) or not isinstance(hbs[slot_idx], dict):
        return {}
    hb = hbs[slot_idx]
    return {
        "meta_slot": int(hb.get("meta_slot", 0)) if hb.get("meta_slot") is not None else 0,
        "attack_hdr": _canon_attack_hdr(hb.get("attack_hdr")),
        "attack_boxes": _canon_box_list(hb.get("attack_boxes")),
        "guard_boxes": _canon_box_list(hb.get("guard_boxes")),
        "hurtboxes": _canon_box_list(hb.get("hurtboxes")),
        "pushbox": _canon_box(hb.get("pushbox")),
    }


def _classify_kf_phases(kfs: list[dict[str, Any]], hbs: list[Any]) -> list[str]:
    atk_indices: list[int] = []
    for ki, kf in enumerate(kfs):
        if not isinstance(kf, dict):
            continue
        sl = int(kf.get("hb_slot", -1))
        dhb = _deref_hb(hbs, sl)
        if dhb.get("attack_boxes") or int((dhb.get("attack_hdr") or {}).get("damage") or 0) > 0:
            atk_indices.append(ki)
    if not atk_indices:
        return ["neutral"] * len(kfs)
    first_atk, last_atk = atk_indices[0], atk_indices[-1]
    phases: list[str] = []
    for ki in range(len(kfs)):
        if ki < first_atk:
            phases.append("startup")
        elif ki <= last_atk:
            phases.append("active")
        else:
            phases.append("recovery")
    return phases


def compute_dereferenced_anim_diff(
    base_proj: dict[str, Any],
    cand_proj: dict[str, Any],
    anim_id: int | str,
) -> dict[str, Any]:
    """Compare one animation between `base_proj` and `cand_proj` by DEREFERENCING `hb_slot` contents.

    - Equivalent CoW slot splits (#51 -> #181 with identical non-target fields) produce ZERO noise diffs!
    - Any real change to `damage`, `chip_stun`, `hit_prop`, `hit_flag`, boxes, `meta_slot`, `dur`, `dx/dy`,
      or control bytes is captured with exact field path, phase, before & after values!
    """
    aid = int(anim_id)
    aid_s = str(aid)
    b_kfs = (base_proj.get("animations") or {}).get(aid_s) or []
    c_kfs = (cand_proj.get("animations") or {}).get(aid_s) or []
    b_hbs = base_proj.get("hitboxes") or []
    c_hbs = cand_proj.get("hitboxes") or []

    b_fd = compute_anim_frame_data(b_kfs, b_hbs) if isinstance(b_kfs, list) and b_kfs else {}
    c_fd = compute_anim_frame_data(c_kfs, c_hbs) if isinstance(c_kfs, list) and c_kfs else {}

    field_diffs: list[dict[str, Any]] = []
    slot_remaps: list[dict[str, Any]] = []

    if len(b_kfs) != len(c_kfs):
        field_diffs.append({
            "anim_id": aid,
            "kf_idx": None,
            "phase": "neutral",
            "field": "keyframe_count",
            "label": _FIELD_LABELS_ZH["keyframe_count"],
            "before": len(b_kfs),
            "after": len(c_kfs),
        })

    b_phases = _classify_kf_phases(b_kfs, b_hbs) if isinstance(b_kfs, list) else []
    c_phases = _classify_kf_phases(c_kfs, c_hbs) if isinstance(c_kfs, list) else []

    for ki in range(min(len(b_kfs), len(c_kfs))):
        bk = b_kfs[ki] if isinstance(b_kfs[ki], dict) else {}
        ck = c_kfs[ki] if isinstance(c_kfs[ki], dict) else {}
        phase = b_phases[ki] if ki < len(b_phases) else (c_phases[ki] if ki < len(c_phases) else "neutral")

        # Keyframe scalar fields (dur, dx, dy, b2, b3, b4)
        for sk in ("dur", "dx", "dy", "b2", "b3", "b4"):
            bv = bk.get(sk)
            cv = ck.get(sk)
            if bv is None and cv is None:
                continue
            if bv != cv:
                lbl = (
                    f"第 {ki + 1} 帧{_PHASE_LABELS_ZH.get(phase, '')}时长 (dur)"
                    if sk == "dur"
                    else _FIELD_LABELS_ZH.get(sk, sk)
                )
                field_diffs.append({
                    "anim_id": aid,
                    "kf_idx": ki,
                    "phase": phase,
                    "field": sk,
                    "label": lbl,
                    "before": bv,
                    "after": cv,
                })

        # Dereference hitbox slot!
        b_sl = int(bk.get("hb_slot", -1))
        c_sl = int(ck.get("hb_slot", -1))
        b_dhb = _deref_hb(b_hbs, b_sl)
        c_dhb = _deref_hb(c_hbs, c_sl)

        if b_sl != c_sl:
            slot_remaps.append({"kf_idx": ki, "from_slot": b_sl, "to_slot": c_sl})

        # Compare attack_hdr key-by-key
        b_hdr = b_dhb.get("attack_hdr") or {}
        c_hdr = c_dhb.get("attack_hdr") or {}
        for hk in sorted(set(b_hdr.keys()) | set(c_hdr.keys())):
            bv = b_hdr.get(hk)
            cv = c_hdr.get(hk)
            if bv != cv:
                fpath = f"attack_hdr.{hk}"
                field_diffs.append({
                    "anim_id": aid,
                    "kf_idx": ki,
                    "phase": phase,
                    "field": fpath,
                    "label": _FIELD_LABELS_ZH.get(fpath, fpath),
                    "before": bv,
                    "after": cv,
                })

        # Compare hitbox geometry & meta_slot
        for gk in ("meta_slot", "attack_boxes", "guard_boxes", "hurtboxes", "pushbox"):
            bv = b_dhb.get(gk)
            cv = c_dhb.get(gk)
            if bv != cv:
                field_diffs.append({
                    "anim_id": aid,
                    "kf_idx": ki,
                    "phase": phase,
                    "field": gk,
                    "label": _FIELD_LABELS_ZH.get(gk, gk),
                    "before": bv,
                    "after": cv,
                })

    frame_deltas = {
        "startup": (int(c_fd["startup"]) - int(b_fd["startup"])) if (c_fd.get("startup") is not None and b_fd.get("startup") is not None) else 0,
        "active": (int(c_fd["active"]) - int(b_fd["active"])) if (c_fd.get("active") is not None and b_fd.get("active") is not None) else 0,
        "recovery": (int(c_fd["recovery"]) - int(b_fd["recovery"])) if (c_fd.get("recovery") is not None and b_fd.get("recovery") is not None) else 0,
        "total": int(c_fd.get("total_frames") or 0) - int(b_fd.get("total_frames") or 0),
    }
    b_dmg = b_fd.get("max_damage")
    c_dmg = c_fd.get("max_damage")
    dmg_delta = (int(c_dmg) - int(b_dmg)) if (b_dmg is not None and c_dmg is not None) else 0

    return {
        "anim_id": aid,
        "changed": len(field_diffs) > 0,
        "field_diffs": field_diffs,
        "slot_remaps": slot_remaps,
        "baseline_damage": b_dmg,
        "current_damage": c_dmg,
        "damage_delta": dmg_delta,
        "baseline_frame_data": b_fd,
        "current_frame_data": c_fd,
        "frame_deltas": frame_deltas,
    }


def compute_all_dereferenced_diffs(
    base_proj: dict[str, Any],
    cand_proj: dict[str, Any],
) -> dict[int, dict[str, Any]]:
    """Return dereferenced diffs ONLY for animations whose actual dereferenced content changed."""
    b_anims = base_proj.get("animations") or {}
    c_anims = cand_proj.get("animations") or {}
    out: dict[int, dict[str, Any]] = {}
    all_keys = sorted(
        {int(k) for k in set(b_anims.keys()) | set(c_anims.keys()) if str(k).lstrip("-").isdigit()}
    )
    for aid in all_keys:
        d = compute_dereferenced_anim_diff(base_proj, cand_proj, aid)
        if d["changed"]:
            out[aid] = d
    return out


def _is_field_allowed_by_target_aspects(fd: dict[str, Any], target_aspects: set[str]) -> bool:
    field = str(fd.get("field") or "")
    phase = str(fd.get("phase") or "")
    if field == "attack_hdr.damage":
        return "damage" in target_aspects
    if field == "dur":
        if phase == "startup":
            return "startup" in target_aspects
        if phase == "active":
            return "active" in target_aspects
        if phase == "recovery":
            return "recovery" in target_aspects
        return bool(target_aspects & {"startup", "active", "recovery"})
    if field in ("attack_boxes", "guard_boxes"):
        return "hitbox" in target_aspects
    return False


def evaluate_field_level_violations(
    anim_diff: dict[str, Any],
    acceptance_intent: dict[str, Any] | None,
    *,
    anim_id: int,
) -> list[dict[str, Any]]:
    """Enforce named protected fields (`chip_stun`, `hit_prop`, etc.), protected aspects, and strict whitelists.

    Equivalent CoW slot remaps produce 0 field_diffs and therefore 0 violations!
    """
    if not isinstance(acceptance_intent, dict) or not anim_diff:
        return []
    field_diffs = list(anim_diff.get("field_diffs") or [])
    if not field_diffs:
        return []

    t_asps = {str(a).strip().lower() for a in (acceptance_intent.get("target_aspects") or []) if str(a).strip()}
    for act in (acceptance_intent.get("actions") or []):
        if isinstance(act, dict) and act.get("aspect"):
            t_asps.add(str(act["aspect"]).strip().lower())
    p_asps = {str(a).strip().lower() for a in (acceptance_intent.get("protected_aspects") or []) if str(a).strip()}
    p_fields = {str(f).strip().lower() for f in (acceptance_intent.get("protected_fields") or []) if str(f).strip()}
    constraints = acceptance_intent.get("constraints") if isinstance(acceptance_intent.get("constraints"), dict) else {}
    strict_wl = bool(acceptance_intent.get("strict_field_whitelist") or constraints.get("strict_field_whitelist"))
    frames_unch = bool(constraints.get("frames_unchanged") or ("frames" in p_asps))
    preserve_dmg = bool(constraints.get("preserve_damage", "damage" not in t_asps))

    # Build a friendly "keep target edit" suffix for minimal-fix suggestions
    keep_hint_parts: list[str] = []
    if "damage" in t_asps and anim_diff.get("current_damage") is not None:
        keep_hint_parts.append(f"伤害 {anim_diff['current_damage']} 保留")
    if "recovery" in t_asps:
        cur_rec = (anim_diff.get("current_frame_data") or {}).get("recovery")
        if cur_rec is not None:
            keep_hint_parts.append(f"收招 {cur_rec}f 保留")
    if "startup" in t_asps:
        cur_st = (anim_diff.get("current_frame_data") or {}).get("startup")
        if cur_st is not None:
            keep_hint_parts.append(f"起手 {cur_st}f 保留")
    keep_suffix = f"，{'、'.join(keep_hint_parts)}" if keep_hint_parts else ""

    def _fmt_val(v: Any) -> str:
        if isinstance(v, (int, float, str)):
            return str(v)
        return json.dumps(v, ensure_ascii=False)

    violations: list[dict[str, Any]] = []
    for fd in field_diffs:
        field = str(fd.get("field") or "")
        phase = str(fd.get("phase") or "")
        label = str(fd.get("label") or field)
        bv = fd.get("before")
        av = fd.get("after")
        rule_hit = ""

        # 1. Explicit named protected field
        short_field = field.split(".", 1)[-1]
        if short_field in p_fields or field in p_fields or (field in ("dx", "dy") and "offset" in p_fields):
            rule_hit = f"命中明确保护字段「{label}」"

        # 2. Protected aspects / frame lock
        if not rule_hit:
            if field == "attack_hdr.damage" and (preserve_dmg or "damage" in p_asps):
                rule_hit = "禁止修改伤害数值"
            elif field in ("dur", "keyframe_count"):
                if frames_unch:
                    rule_hit = "本轮禁止改动任何帧数"
                elif field == "dur" and phase in p_asps:
                    rule_hit = f"本轮保护「{_PHASE_LABELS_ZH.get(phase, phase)}」不可改动"
            elif field in ("attack_boxes", "guard_boxes", "hurtboxes", "pushbox") and "hitbox" in p_asps:
                rule_hit = "本轮禁止改动判定框"

        # 3. Strict field whitelist ("只改伤害" / "不要改其他任何属性")
        if not rule_hit and strict_wl and t_asps:
            if not _is_field_allowed_by_target_aspects(fd, t_asps):
                rule_hit = "超出本轮「只改指定属性」白名单"

        if rule_hit:
            b_s = _fmt_val(bv)
            a_s = _fmt_val(av)
            minimal_fix = f"{label} ({field}) {b_s} → {a_s}，请恢复为 {b_s}{keep_suffix}"
            violations.append({
                "anim_id": int(anim_id),
                "kf_idx": fd.get("kf_idx"),
                "phase": phase,
                "field": field,
                "label": label,
                "before": bv,
                "after": av,
                "rule": rule_hit,
                "minimal_fix": minimal_fix,
                "message": f"动作 #{anim_id} {rule_hit}：{minimal_fix}",
            })
    return violations


def build_move_baseline_summary(
    proj: dict[str, Any],
    anim_id: int | str,
    *,
    vanilla_bundle: dict[str, Any] | None = None,
    base_rom_path: str | Path | None = None,
) -> dict[str, Any]:
    """Build a compact, authoritative snapshot summary for `anim_id` (plus vanilla reference values)."""
    aid = int(anim_id)
    aid_s = str(aid)
    kfs = (proj.get("animations") or {}).get(aid_s) or []
    hbs = proj.get("hitboxes") or []
    fd = compute_anim_frame_data(kfs, hbs) if isinstance(kfs, list) and kfs else {}

    # Extract primary attack header values from first active attack keyframe
    atk_hdr: dict[str, Any] = {}
    for kf in (kfs if isinstance(kfs, list) else []):
        if not isinstance(kf, dict):
            continue
        dhb = _deref_hb(hbs, int(kf.get("hb_slot", -1)))
        hdr = dhb.get("attack_hdr") or {}
        if hdr and (dhb.get("attack_boxes") or int(hdr.get("damage") or 0) > 0):
            atk_hdr = hdr
            break

    summary: dict[str, Any] = {
        "target_anim_id": aid,
        "damage": fd.get("max_damage"),
        "chip_stun": atk_hdr.get("chip_stun"),
        "hit_prop": atk_hdr.get("hit_prop"),
        "hit_flag": atk_hdr.get("hit_flag"),
        "startup": fd.get("startup"),
        "active": fd.get("active"),
        "recovery": fd.get("recovery"),
        "total_frames": fd.get("total_frames"),
        "durations": [int(kf.get("dur", 0)) for kf in kfs if isinstance(kf, dict)],
        "hb_slots": [int(kf.get("hb_slot", -1)) for kf in kfs if isinstance(kf, dict)],
    }

    vb = vanilla_bundle
    if vb is None and proj.get("project_kind") == "vanilla_mod" and proj.get("vanilla_slot") is not None:
        try:
            from .vanilla_decoder import get_vanilla_fighter_bundle
            vb = get_vanilla_fighter_bundle(int(proj["vanilla_slot"]), base_rom_path=str(base_rom_path) if base_rom_path else None)
        except Exception:
            vb = None
    if isinstance(vb, dict):
        vkfs = (vb.get("animations") or {}).get(aid_s) or []
        vhbs = vb.get("hitboxes") or []
        if isinstance(vkfs, list) and vkfs:
            vfd = compute_anim_frame_data(vkfs, vhbs)
            summary["vanilla_damage"] = vfd.get("max_damage")
            summary["vanilla_startup"] = vfd.get("startup")
            summary["vanilla_active"] = vfd.get("active")
            summary["vanilla_recovery"] = vfd.get("recovery")
            summary["vanilla_total_frames"] = vfd.get("total_frames")
        van_diffs = compute_all_dereferenced_diffs(vb, proj)
        summary["historical_changed_anims_vs_vanilla"] = sorted(van_diffs.keys())
    return summary


def list_char_snapshots(pid: str) -> list[dict[str, Any]]:
    return list_project_snapshots(project_dir(pid))


def restore_char_snapshot(pid: str, snapshot_id: str) -> dict[str, Any]:
    pdir = project_dir(pid)
    cfg = load_project_json(pid)
    rels = _list_character_asset_rel_paths(pdir, cfg)
    rev_info = sync_project_revision(pdir, cfg, rels)
    res = restore_project_snapshot(
        pdir,
        snapshot_id,
        current_revision=rev_info["revision"],
        config_rel_path="character.json",
        current_asset_rel_paths=rels,
        reload_config_fn=lambda: load_project_json(pid),
        list_assets_fn=lambda: _list_character_asset_rel_paths(pdir, load_project_json(pid)),
        auto_backup=True,
    )
    # Rebuild derived voice_bank.bin if non-vanilla voices exist
    restored_cfg = load_project_json(pid)
    if restored_cfg.get("project_kind") != "vanilla_mod":
        vdir = pdir / "voices"
        if vdir.is_dir() and any(vdir.glob("*.wav")):
            compile_project_voice_bank(vdir, _ensure_voices_cfg(restored_cfg), pdir / "voice_bank.bin")
    return res


def get_project_review_state(pid: str) -> dict[str, Any]:
    pdir = project_dir(pid)
    rev = get_project_revision(pid)["revision"]
    return load_project_review(pdir, current_revision=rev)


def update_project_review_state(pid: str, patch: dict[str, Any]) -> dict[str, Any]:
    pdir = project_dir(pid)
    rev = get_project_revision(pid)["revision"]
    return save_project_review(pdir, patch, current_revision=rev)


def get_project_acceptance_state(pid: str) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    pdir = project_dir(pid)
    rev = get_project_revision(pid)["revision"]
    return load_latest_acceptance_report(pdir, current_revision=rev), load_acceptance_history(pdir)


def compute_project_diff_summary(
    pid: str,
    proj: dict[str, Any] | None = None,
    *,
    baseline_snapshot_id: str | None = None,
    base_rom_path: str | Path | None = None,
) -> dict[str, Any]:
    """Compute UNTRUNCATED diff summary of a project against vanilla ROM and/or previous snapshot.

    Distinguishes:
      - `changed_animations_vs_vanilla`: all animation IDs differing from unmodified vanilla ROM
      - `changed_animations_vs_prev_snapshot`: animations differing from the latest prior snapshot (current round)
      - `changed_animations_via_hitboxes`: animations whose keyframes reference a modified hitbox slot
      - `all_changed_animations`: complete untruncated union of modified animations
      - `has_real_content_diff`: whether real gameplay/content edits exist beyond initial empty/vanilla creation
    """
    from .storage_core import load_snapshot_config_json

    cur = proj if isinstance(proj, dict) else load_project_json(pid)
    pdir = project_dir(pid)
    cur_rev = get_project_revision(pid, cur)["revision"]
    is_vanilla = cur.get("project_kind") == "vanilla_mod" and cur.get("vanilla_slot") is not None

    changed_vs_vanilla: list[int] = []
    changed_hb_indices: list[int] = []
    changed_physics = False
    changed_palettes = False
    changed_nmo = False

    cur_anims = cur.get("animations") or {}
    cur_hbs = cur.get("hitboxes") or []

    if is_vanilla:
        try:
            from .vanilla_decoder import get_vanilla_fighter_bundle

            vslot = int(cur["vanilla_slot"])
            vb = get_vanilla_fighter_bundle(vslot, base_rom_path=str(base_rom_path) if base_rom_path else None)
            orig_anims = vb.get("animations") or {}
            for aid_s, kfs in cur_anims.items():
                if orig_anims.get(str(aid_s)) != kfs:
                    try:
                        changed_vs_vanilla.append(int(aid_s))
                    except Exception:
                        pass
            orig_hbs = vb.get("hitboxes") or []
            for idx_h in range(max(len(cur_hbs), len(orig_hbs))):
                c_hb = cur_hbs[idx_h] if idx_h < len(cur_hbs) else None
                o_hb = orig_hbs[idx_h] if idx_h < len(orig_hbs) else None
                if c_hb != o_hb:
                    changed_hb_indices.append(idx_h)
            changed_physics = bool(cur.get("physics") and cur.get("physics") != vb.get("physics"))
            changed_palettes = bool(cur.get("palettes") and cur.get("palettes") != vb.get("palettes"))
        except Exception:
            pass
        nmo = cur.get("native_move_overrides") or {}
        changed_nmo = bool((nmo.get("moves") or {}) or (nmo.get("fx_hitboxes") or {}))

    # Compare against explicit baseline_snapshot_id OR latest prior snapshot with different revision
    changed_vs_prev_snap: list[int] = []
    prev_snap_id: str | None = None
    prev_snap_rev: str | None = None
    snaps = list_char_snapshots(pid)
    snap_ref = None
    if baseline_snapshot_id:
        snap_ref = next((s for s in snaps if s.get("snapshot_id") == baseline_snapshot_id), None)
    else:
        for s in snaps:
            if s.get("revision") and s.get("revision") != cur_rev:
                snap_ref = s
                break
    if snap_ref is not None:
        prev_snap_id = str(snap_ref.get("snapshot_id") or "")
        prev_snap_rev = str(snap_ref.get("revision") or "")
        snap_cfg = load_snapshot_config_json(pdir, prev_snap_id)
        if isinstance(snap_cfg, dict):
            s_anims = snap_cfg.get("animations") or {}
            for aid_s, kfs in cur_anims.items():
                if s_anims.get(str(aid_s)) != kfs:
                    try:
                        changed_vs_prev_snap.append(int(aid_s))
                    except Exception:
                        pass
            if not is_vanilla:
                s_hbs = snap_cfg.get("hitboxes") or []
                for idx_h in range(max(len(cur_hbs), len(s_hbs))):
                    c_hb = cur_hbs[idx_h] if idx_h < len(cur_hbs) else None
                    o_hb = s_hbs[idx_h] if idx_h < len(s_hbs) else None
                    if c_hb != o_hb:
                        changed_hb_indices.append(idx_h)
                changed_physics = bool(cur.get("physics") != snap_cfg.get("physics"))
                changed_palettes = bool(cur.get("palettes") != snap_cfg.get("palettes"))

    hb_set = set(changed_hb_indices)
    changed_via_hb: list[int] = []
    if hb_set:
        for aid_s, kfs in cur_anims.items():
            if not isinstance(kfs, list):
                continue
            if any(int(fr.get("hb_slot", -1)) in hb_set for fr in kfs if isinstance(fr, dict)):
                try:
                    changed_via_hb.append(int(aid_s))
                except Exception:
                    pass

    smode = str(cur.get("vanilla_skill_mode") or "hybrid").lower() if is_vanilla else "replace"
    skills = cur.get("skills") or {}
    enabled_skills = [k for k, v in skills.items() if isinstance(v, dict) and v.get("enabled", True)]
    if is_vanilla and smode == "vanilla":
        enabled_skills = []

    changed_vs_vanilla = sorted(set(changed_vs_vanilla))
    changed_vs_prev_snap = sorted(set(changed_vs_prev_snap))
    changed_via_hb = sorted(set(changed_via_hb))
    if is_vanilla:
        all_changed = sorted(set(changed_vs_vanilla) | set(changed_via_hb))
    else:
        all_changed = sorted(set(changed_vs_prev_snap) | set(changed_via_hb))

    has_real_diff = bool(
        all_changed
        or changed_hb_indices
        or changed_physics
        or changed_palettes
        or changed_nmo
        or (is_vanilla and smode != "vanilla" and bool(enabled_skills))
    )
    if not is_vanilla and not has_real_diff:
        # Original fighter: check if user has added/edited frames beyond a single blank/placeholder frame
        fdir = pdir / "frames"
        n_disk_frames = len(list(fdir.glob("*.npy"))) if fdir.exists() else 0
        if n_disk_frames > 1:
            has_real_diff = True

    return {
        "project_id": pid,
        "revision": cur_rev,
        "project_kind": cur.get("project_kind", "original"),
        "prev_snapshot_id": prev_snap_id,
        "prev_snapshot_revision": prev_snap_rev,
        "changed_animations_vs_vanilla": changed_vs_vanilla,
        "changed_animations_vs_prev_snapshot": changed_vs_prev_snap,
        "changed_animations_via_hitboxes": changed_via_hb,
        "all_changed_animations": all_changed,
        "changed_hitbox_indices": sorted(set(changed_hb_indices)),
        "changed_physics": changed_physics,
        "changed_palettes": changed_palettes,
        "changed_native_move_overrides": changed_nmo,
        "enabled_custom_skills": enabled_skills,
        "has_real_content_diff": has_real_diff,
    }


def compute_animation_comparison(pid: str, anim_id: int | str, snapshot_id: str | None = None) -> dict[str, Any]:
    """Compare an animation's current frame data against vanilla ROM baseline AND the previous snapshot."""
    from .storage_core import load_snapshot_config_json
    aid = str(int(anim_id))
    cur = load_project_json(pid)
    pdir = project_dir(pid)
    cur_rev = get_project_revision(pid, cur)["revision"]
    cur_kfs = cur.get("animations", {}).get(aid) or []
    cur_hbs = cur.get("hitboxes") or []
    cur_fd = compute_anim_frame_data(cur_kfs, cur_hbs)

    def _earliest_cancel_or_guard_frame(kfs: list[dict[str, Any]], fd: dict[str, Any]) -> dict[str, Any]:
        tot = int(fd.get("total_frames") or 0)
        # In Treasure's 1994 engine, the fighter returns to neutral/guardable right after the final keyframe ends
        # (unless an earlier cancelable recovery keyframe allows dash/special cancel).
        last_cancel_start = None
        acc = 0
        for idx_k, fr in enumerate(kfs):
            dur = 8 if fr.get("dur") == 255 else max(1, int(fr.get("dur", 1)))
            if idx_k == len(kfs) - 1:
                last_cancel_start = acc
            acc += dur
        return {
            "total_frames": tot,
            "earliest_guard_frame": tot + 1 if tot > 0 else None,
            "last_keyframe_start": last_cancel_start,
            "last_keyframe_dur": int(kfs[-1].get("dur", 0)) if kfs else 0,
            "durations": [int(fr.get("dur", 0)) for fr in kfs],
        }

    baseline_kfs = None
    baseline_hbs = None
    baseline_all_anims: dict[str, Any] | None = None
    baseline_source = "none"
    if snapshot_id:
        snap_cfg = load_snapshot_config_json(pdir, str(snapshot_id))
        if isinstance(snap_cfg, dict):
            baseline_all_anims = snap_cfg.get("animations") or {}
            baseline_kfs = baseline_all_anims.get(aid)
            baseline_hbs = snap_cfg.get("hitboxes") or cur_hbs
            baseline_source = f"snapshot:{snapshot_id}"
    if baseline_kfs is None and cur.get("project_kind") == "vanilla_mod" and cur.get("vanilla_slot") is not None:
        try:
            from .vanilla_decoder import get_vanilla_fighter_bundle
            vb = get_vanilla_fighter_bundle(int(cur["vanilla_slot"]))
            baseline_all_anims = vb.get("animations") or {}
            baseline_kfs = baseline_all_anims.get(aid)
            baseline_hbs = vb.get("hitboxes") or cur_hbs
            baseline_source = f"vanilla_slot_{cur['vanilla_slot']}"
        except Exception:
            pass
    if baseline_kfs is None:
        snaps = list_char_snapshots(pid)
        if snaps:
            oldest = snaps[-1]
            snap_cfg = load_snapshot_config_json(pdir, str(oldest.get("snapshot_id") or ""))
            if isinstance(snap_cfg, dict):
                baseline_all_anims = snap_cfg.get("animations") or {}
                baseline_kfs = baseline_all_anims.get(aid)
                baseline_hbs = snap_cfg.get("hitboxes") or cur_hbs
                baseline_source = f"snapshot:{oldest.get('snapshot_id')}"

    # Check if any other animation shares the exact same hitbox slots (B01!)
    cur_hb_slots = {int(fr.get("hb_slot", -1)) for fr in cur_kfs}
    shared_with: list[int] = []
    shared_hitbox_details: list[dict[str, Any]] = []
    for sl in sorted(s for s in cur_hb_slots if s >= 0):
        refs_sl = get_hitbox_slot_references(cur, sl)
        if len(refs_sl) > 1:
            shared_hitbox_details.append({"hb_slot": sl, "references": refs_sl})
            for r in refs_sl:
                if int(r["anim_id"]) != int(aid):
                    shared_with.append(int(r["anim_id"]))
    shared_with = sorted(set(shared_with))

    # Count ALL other animations that differ from baseline — BOTH keyframe changes AND shared-hitbox splash (B01!)
    other_changed_anims: list[int] = []
    other_changed_details: list[dict[str, Any]] = []
    if isinstance(baseline_all_anims, dict):
        from .treasure_tables import ANIM_META_BY_ID
        base_hbs_list = baseline_hbs if isinstance(baseline_hbs, list) else []
        for o_aid, o_kfs in (cur.get("animations") or {}).items():
            if str(o_aid) == aid or not isinstance(o_kfs, list):
                continue
            b_okfs = baseline_all_anims.get(str(o_aid))
            kf_diff = (b_okfs != o_kfs)
            hb_diff_slots: list[int] = []
            if base_hbs_list and isinstance(cur_hbs, list):
                o_slots = sorted({int(fr.get("hb_slot", -1)) for fr in o_kfs if isinstance(fr, dict)})
                for sl in o_slots:
                    if sl < 0:
                        continue
                    c_hb = cur_hbs[sl] if sl < len(cur_hbs) else None
                    b_hb = base_hbs_list[sl] if sl < len(base_hbs_list) else None
                    if c_hb != b_hb:
                        hb_diff_slots.append(sl)
            if kf_diff or hb_diff_slots:
                o_id_int = int(o_aid)
                other_changed_anims.append(o_id_int)
                meta_o = ANIM_META_BY_ID.get(o_id_int) or {}
                o_cur_fd = compute_anim_frame_data(o_kfs, cur_hbs)
                o_base_fd = compute_anim_frame_data(b_okfs, base_hbs_list) if (isinstance(b_okfs, list) and base_hbs_list) else None
                via_parts: list[str] = []
                if hb_diff_slots:
                    dmg_part = ""
                    if o_base_fd and o_cur_fd.get("max_damage") != o_base_fd.get("max_damage"):
                        dmg_part = f" 伤害 {o_base_fd.get('max_damage')}→{o_cur_fd.get('max_damage')}"
                    via_parts.append(f"共用判定槽 {','.join('#' + str(s) for s in hb_diff_slots)}{dmg_part}")
                if kf_diff:
                    via_parts.append("关键帧脚本变化")
                other_changed_details.append({
                    "anim_id": o_id_int,
                    "name": meta_o.get("name") or f"动作 #{o_id_int}",
                    "input": meta_o.get("input") or "",
                    "via": " + ".join(via_parts),
                    "hb_slots": hb_diff_slots,
                    "baseline_damage": o_base_fd.get("max_damage") if o_base_fd else None,
                    "current_damage": o_cur_fd.get("max_damage"),
                })

    cur_timing = _earliest_cancel_or_guard_frame(cur_kfs, cur_fd)
    base_fd = compute_anim_frame_data(baseline_kfs, baseline_hbs) if baseline_kfs else None
    base_timing = _earliest_cancel_or_guard_frame(baseline_kfs, base_fd) if (baseline_kfs and base_fd) else None
    delta = None
    if base_fd and base_timing:
        delta = {
            "total_frames": (cur_fd["total_frames"] or 0) - (base_fd["total_frames"] or 0),
            "startup": (cur_fd["startup"] - base_fd["startup"]) if (cur_fd["startup"] is not None and base_fd["startup"] is not None) else 0,
            "active": (cur_fd["active"] - base_fd["active"]) if (cur_fd["active"] is not None and base_fd["active"] is not None) else 0,
            "recovery": (cur_fd["recovery"] - base_fd["recovery"]) if (cur_fd["recovery"] is not None and base_fd["recovery"] is not None) else 0,
            "earliest_guard_frame": (cur_timing["earliest_guard_frame"] - base_timing["earliest_guard_frame"])
            if (cur_timing["earliest_guard_frame"] is not None and base_timing["earliest_guard_frame"] is not None)
            else 0,
            "max_damage": (cur_fd["max_damage"] or 0) - (base_fd["max_damage"] or 0),
        }

    baseline_label = "原版基准" if baseline_source.startswith("vanilla_slot_") else (
        f"快照 {baseline_source.split(':', 1)[1]}" if baseline_source.startswith("snapshot:") else "基准"
    )
    if baseline_source.startswith("vanilla_slot_"):
        baseline_label = f"原版 {cur.get('vanilla_name_zh') or 'ROM'}"
    elif baseline_source.startswith("snapshot:"):
        sid_ref = baseline_source.split(":", 1)[1]
        for sn in list_char_snapshots(pid):
            if sn.get("snapshot_id") == sid_ref and sn.get("label"):
                baseline_label = f"快照：{sn['label']}"
                break

    cur_out = {
        **cur_fd,
        **cur_timing,
        "recovery_frames": cur_fd.get("recovery"),
        "earliest_actionable_frame": cur_timing.get("earliest_guard_frame"),
        "keyframes": cur_kfs,
    }
    base_out = (
        {
            **base_fd,
            **base_timing,
            "recovery_frames": base_fd.get("recovery"),
            "earliest_actionable_frame": base_timing.get("earliest_guard_frame"),
            "keyframes": baseline_kfs,
        }
        if (base_fd and base_timing)
        else None
    )

    # Also compute delta against the most recent snapshot whose revision differs from current (L01/L03 Round 2 compare!)
    snaps_all = list_char_snapshots(pid)
    prev_snap_meta = None
    for sn in snaps_all:
        if sn.get("revision") and sn.get("revision") != cur_rev:
            prev_snap_meta = sn
            break
    prev_snap_out = None
    delta_vs_prev = None
    prev_snap_id = None
    prev_snap_label = None
    prev_snap_rev = None
    if prev_snap_meta is not None:
        prev_snap_id = str(prev_snap_meta.get("snapshot_id") or "")
        prev_snap_rev = str(prev_snap_meta.get("revision") or "")
        prev_snap_label = f"上版快照：{prev_snap_meta.get('label') or prev_snap_id}"
        ps_cfg = load_snapshot_config_json(pdir, prev_snap_id)
        if isinstance(ps_cfg, dict):
            ps_kfs = (ps_cfg.get("animations") or {}).get(aid)
            ps_hbs = ps_cfg.get("hitboxes") or cur_hbs
            if isinstance(ps_kfs, list) and ps_kfs:
                ps_fd = compute_anim_frame_data(ps_kfs, ps_hbs)
                ps_timing = _earliest_cancel_or_guard_frame(ps_kfs, ps_fd)
                prev_snap_out = {
                    **ps_fd,
                    **ps_timing,
                    "recovery_frames": ps_fd.get("recovery"),
                    "earliest_actionable_frame": ps_timing.get("earliest_guard_frame"),
                    "keyframes": ps_kfs,
                }
                delta_vs_prev = {
                    "total_frames": (cur_fd["total_frames"] or 0) - (ps_fd["total_frames"] or 0),
                    "startup": (cur_fd["startup"] - ps_fd["startup"]) if (cur_fd["startup"] is not None and ps_fd["startup"] is not None) else 0,
                    "active": (cur_fd["active"] - ps_fd["active"]) if (cur_fd["active"] is not None and ps_fd["active"] is not None) else 0,
                    "recovery": (cur_fd["recovery"] - ps_fd["recovery"]) if (cur_fd["recovery"] is not None and ps_fd["recovery"] is not None) else 0,
                    "earliest_guard_frame": (cur_timing["earliest_guard_frame"] - ps_timing["earliest_guard_frame"])
                    if (cur_timing["earliest_guard_frame"] is not None and ps_timing["earliest_guard_frame"] is not None)
                    else 0,
                    "max_damage": (cur_fd["max_damage"] or 0) - (ps_fd["max_damage"] or 0),
                }

    # Round 5: Also compute comparison against the active frozen round_baseline snapshot (if bound)!
    round_snap_id: str | None = None
    round_snap_rev: str | None = None
    round_snap_out = None
    delta_vs_round = None
    other_changed_vs_round: list[int] = []
    other_changed_vs_round_details: list[dict[str, Any]] = []
    historical_changed_anims: list[int] = []
    try:
        rv_st = get_project_review_state(pid)
        ai_rec = rv_st.get("active_intent") if isinstance(rv_st, dict) else None
        if isinstance(ai_rec, dict) and ai_rec.get("project_id") == pid and ai_rec.get("baseline_snapshot_id"):
            round_snap_id = str(ai_rec["baseline_snapshot_id"])
            round_snap_rev = str(ai_rec.get("baseline_revision") or "")
            rb_cfg = load_snapshot_config_json(pdir, round_snap_id)
            if isinstance(rb_cfg, dict):
                rb_kfs = (rb_cfg.get("animations") or {}).get(aid)
                rb_hbs = rb_cfg.get("hitboxes") or cur_hbs
                if isinstance(rb_kfs, list) and rb_kfs:
                    rb_fd = compute_anim_frame_data(rb_kfs, rb_hbs)
                    rb_timing = _earliest_cancel_or_guard_frame(rb_kfs, rb_fd)
                    round_snap_out = {
                        **rb_fd,
                        **rb_timing,
                        "recovery_frames": rb_fd.get("recovery"),
                        "earliest_actionable_frame": rb_timing.get("earliest_guard_frame"),
                        "keyframes": rb_kfs,
                    }
                    delta_vs_round = {
                        "total_frames": (cur_fd["total_frames"] or 0) - (rb_fd["total_frames"] or 0),
                        "startup": (cur_fd["startup"] - rb_fd["startup"]) if (cur_fd["startup"] is not None and rb_fd["startup"] is not None) else 0,
                        "active": (cur_fd["active"] - rb_fd["active"]) if (cur_fd["active"] is not None and rb_fd["active"] is not None) else 0,
                        "recovery": (cur_fd["recovery"] - rb_fd["recovery"]) if (cur_fd["recovery"] is not None and rb_fd["recovery"] is not None) else 0,
                        "earliest_guard_frame": (cur_timing["earliest_guard_frame"] - rb_timing["earliest_guard_frame"])
                        if (cur_timing["earliest_guard_frame"] is not None and rb_timing["earliest_guard_frame"] is not None)
                        else 0,
                        "max_damage": (cur_fd["max_damage"] or 0) - (rb_fd["max_damage"] or 0),
                    }
                from .treasure_tables import ANIM_META_BY_ID
                rdiffs = compute_all_dereferenced_diffs(rb_cfg, cur)
                for o_id, od in rdiffs.items():
                    if int(o_id) == int(aid):
                        continue
                    other_changed_vs_round.append(int(o_id))
                    meta_o = ANIM_META_BY_ID.get(int(o_id)) or {}
                    f_parts = [f"{f['label']} {f['before']}→{f['after']}" for f in (od.get("field_diffs") or [])[:3]]
                    other_changed_vs_round_details.append({
                        "anim_id": int(o_id),
                        "name": meta_o.get("name") or f"动作 #{o_id}",
                        "reason": "；".join(f_parts) or "本轮内容变化",
                    })
                historical_changed_anims = sorted(a for a in other_changed_anims if a not in set(other_changed_vs_round))
    except Exception:
        pass

    return {
        "ok": True,
        "project_id": pid,
        "anim_id": int(aid),
        "revision": cur_rev,
        "baseline_source": baseline_source,
        "baseline_label": baseline_label,
        "current": cur_out,
        "baseline": base_out,
        "delta": delta,
        "delta_total": delta["total_frames"] if delta else 0,
        "delta_recovery": delta["recovery"] if delta else 0,
        "prev_snapshot_id": prev_snap_id,
        "prev_snapshot_revision": prev_snap_rev,
        "prev_snapshot_label": prev_snap_label,
        "prev_snapshot": prev_snap_out,
        "delta_vs_prev_snapshot": delta_vs_prev,
        "round_baseline_snapshot_id": round_snap_id,
        "round_baseline_revision": round_snap_rev,
        "round_baseline": round_snap_out,
        "delta_vs_round_baseline": delta_vs_round,
        "shared_hitbox_anims": sorted(shared_with)[:12],
        "shared_hitbox_details": shared_hitbox_details,
        "other_changed_anims": sorted(other_changed_anims),
        "other_changed_details": other_changed_details,
        "other_changed_anims_vs_round_start": sorted(other_changed_vs_round),
        "other_changed_vs_round_details": other_changed_vs_round_details,
        "historical_changed_anims": historical_changed_anims,
        "other_anims_untouched": (len(other_changed_vs_round) == 0 if round_snap_out is not None else len(other_changed_anims) == 0) if isinstance(baseline_all_anims, dict) else None,
    }


MAX_HITBOX_SLOTS = 255


def get_effective_max_hitbox_slots(max_slots: int | None = None) -> int:
    if max_slots is not None:
        return max(1, min(MAX_HITBOX_SLOTS, int(max_slots)))
    env_v = os.environ.get("YYH_MAX_HITBOX_SLOTS", "").strip()
    if env_v.isdigit():
        return max(1, min(MAX_HITBOX_SLOTS, int(env_v)))
    return MAX_HITBOX_SLOTS


def get_hitbox_slot_references(data: dict[str, Any], hb_id: int) -> list[dict[str, Any]]:
    """Return every animation referencing `hb_id`, with catalog name, input & keyframe indices (B01)."""
    from .treasure_tables import ANIM_META_BY_ID
    hbs = data.get("hitboxes") or []
    hb = hbs[hb_id] if 0 <= hb_id < len(hbs) else None
    cur_dmg = int((hb.get("attack_hdr") or {}).get("damage", 0)) if isinstance(hb, dict) else None
    out: list[dict[str, Any]] = []
    anims = data.get("animations") or {}
    for aid_s in sorted(anims.keys(), key=lambda x: int(x) if str(x).isdigit() else 99999):
        if not str(aid_s).isdigit():
            continue
        kfs = anims.get(aid_s)
        if not isinstance(kfs, list):
            continue
        kf_idxs = [idx for idx, fr in enumerate(kfs) if isinstance(fr, dict) and int(fr.get("hb_slot", -1)) == int(hb_id)]
        if kf_idxs:
            aid_i = int(aid_s)
            meta = ANIM_META_BY_ID.get(aid_i) or {}
            out.append({
                "anim_id": aid_i,
                "name": meta.get("name") or f"动作 #{aid_i}",
                "input": meta.get("input") or "",
                "keyframe_indices": kf_idxs,
                "current_damage": cur_dmg,
            })
    return out


def can_allocate_isolated_hitbox_slot(
    data: dict[str, Any],
    source_hb_id: int,
    *,
    max_slots: int | None = None,
    max_bytes: int = 0x2000,
) -> tuple[bool, int | None, str]:
    """Check whether cloning `source_hb_id` fits both 8-bit hb_slot limits AND Treasure 0x2000 hitbox table bytes."""
    import copy as _copy
    from .treasure_tables import serialize_fighter_hitbox_table

    hbs = data.get("hitboxes") or []
    if source_hb_id < 0 or source_hb_id >= len(hbs):
        return False, None, f"源判定槽 #{source_hb_id} 超出范围 (0..{max(0, len(hbs) - 1)})"
    eff_max = get_effective_max_hitbox_slots(max_slots)
    if len(hbs) >= eff_max:
        return False, None, f"判定槽表已达上限（当前 {len(hbs)} / 上限 {eff_max}），无法为单招分配新的独立判定槽"
    new_slot = len(hbs)
    probe_rec = _copy.deepcopy(hbs[source_hb_id])
    probe_rec["id"] = new_slot
    try:
        raw = serialize_fighter_hitbox_table([*hbs, probe_rec], max_bytes=max_bytes)
        if len(raw) > max_bytes:
            return False, None, f"新增独立判定槽后判定表体积将超出 {max_bytes}B 硬件上限"
    except Exception as exc:
        return False, None, f"判定表二进制编码预算不足，无法安全拆分：{exc}"
    return True, new_slot, ""


def isolate_hitbox_for_animation(
    data: dict[str, Any],
    anim_id: int | str,
    hb_id: int,
    *,
    keyframe_indices: list[int] | None = None,
    max_slots: int | None = None,
    max_bytes: int = 0x2000,
) -> dict[str, Any]:
    """Clone shared `hb_id` into a new dedicated slot and redirect ONLY `anim_id`'s keyframes (B01 CoW).

    Never modifies `hb_id` in place or any other animation's keyframes/hitboxes/durations.
    """
    import copy as _copy

    aid_s = str(int(anim_id))
    anims = data.get("animations") or {}
    kfs = anims.get(aid_s)
    if not isinstance(kfs, list) or not kfs:
        raise ValueError(f"动画 #{aid_s} 不存在或为空")
    refs = get_hitbox_slot_references(data, hb_id)
    matching_idxs = [
        i for i, fr in enumerate(kfs)
        if isinstance(fr, dict) and int(fr.get("hb_slot", -1)) == int(hb_id)
        and (keyframe_indices is None or i in keyframe_indices)
    ]
    if not matching_idxs:
        raise ValueError(f"动画 #{aid_s} 未引用判定槽 #{hb_id}")

    other_refs = [r for r in refs if int(r["anim_id"]) != int(aid_s)]
    if not other_refs:
        return {
            "ok": True,
            "isolated": False,
            "already_exclusive": True,
            "old_hb_id": int(hb_id),
            "new_hb_id": int(hb_id),
            "redirected_keyframes": matching_idxs,
            "preserved_anims": [],
        }

    ok_alloc, new_slot, reason = can_allocate_isolated_hitbox_slot(
        data, hb_id, max_slots=max_slots, max_bytes=max_bytes,
    )
    if not ok_alloc or new_slot is None:
        return {
            "ok": False,
            "isolated": False,
            "code": "cannot_isolate_hitbox_slot",
            "error": reason,
            "old_hb_id": int(hb_id),
            "shared_anims": refs,
        }

    hbs = data.setdefault("hitboxes", [])
    cloned = _copy.deepcopy(hbs[hb_id])
    cloned["id"] = int(new_slot)
    hbs.append(cloned)
    for idx in matching_idxs:
        kfs[idx]["hb_slot"] = int(new_slot)

    return {
        "ok": True,
        "isolated": True,
        "already_exclusive": False,
        "old_hb_id": int(hb_id),
        "new_hb_id": int(new_slot),
        "redirected_keyframes": matching_idxs,
        "preserved_anims": other_refs,
    }


def load_project_json(pid: str) -> dict[str, Any]:
    jp = project_dir(pid) / "character.json"
    if not jp.exists():
        raise FileNotFoundError(f"角色工程不存在: {pid}")
    data = json.loads(jp.read_text(encoding="utf-8"))
    data["skills"] = normalize_skills_commands(data.get("skills"))
    data["fx_config"] = normalize_fx_config(data.get("fx_config"))
    return data


def fx_frames_dir(pid: str) -> Path:
    return project_dir(pid) / "fx_frames"


def has_custom_fx_frame(pid: str, fx_key: str) -> bool:
    if fx_key not in FX_SPEC_BY_KEY:
        return False
    return (fx_frames_dir(pid) / f"{fx_key}.npy").exists()


def load_fx_frame_npy(pid: str, fx_key: str, *, data: dict[str, Any] | None = None) -> tuple[np.ndarray, bool]:
    """Load custom FX frame if saved, else generate procedural FX sprite using project's fx_config style."""
    if fx_key not in FX_SPEC_BY_KEY:
        raise ValueError(f"未知特效槽位: {fx_key}")
    spec = FX_SPEC_BY_KEY[fx_key]
    fp = fx_frames_dir(pid) / f"{fx_key}.npy"
    if fp.exists():
        arr = np.load(fp).astype(np.uint8)
        if arr.shape == (spec["h"], spec["w"]):
            return arr, True
    proj = data if data is not None else load_project_json(pid)
    fxc = normalize_fx_config(proj.get("fx_config"))
    st = fxc["slot_styles"].get(fx_key, fxc["global_style"])
    idx = next((i for i, s in enumerate(FX_SPRITE_SPECS) if s["key"] == fx_key), 0)
    return generate_fx_sprite(fx_key, st, seed=(idx + 1) * 100), False


def save_fx_frame_npy(pid: str, fx_key: str, arr: np.ndarray) -> None:
    if fx_key not in FX_SPEC_BY_KEY:
        raise ValueError(f"未知特效槽位: {fx_key}")
    spec = FX_SPEC_BY_KEY[fx_key]
    a = np.asarray(arr, dtype=np.uint8)
    if a.shape != (spec["h"], spec["w"]):
        raise ValueError(f"特效 {fx_key} 尺寸须为 {spec['w']}x{spec['h']}，收到 {a.shape[1]}x{a.shape[0]}")
    pdir = project_dir(pid)
    with project_write_lock(pdir):
        d = fx_frames_dir(pid)
        d.mkdir(parents=True, exist_ok=True)
        _save_npy_atomic(d / f"{fx_key}.npy", a & 0x0F)
        if (pdir / "character.json").is_file():
            try:
                cfg = load_project_json(pid)
                sync_project_revision(pdir, cfg, _list_character_asset_rel_paths(pdir, cfg))
            except Exception:
                pass


def delete_fx_frame_npy(pid: str, fx_key: str) -> bool:
    pdir = project_dir(pid)
    with project_write_lock(pdir):
        fp = fx_frames_dir(pid) / f"{fx_key}.npy"
        if fp.exists():
            fp.unlink()
            if (pdir / "character.json").is_file():
                try:
                    cfg = load_project_json(pid)
                    sync_project_revision(pdir, cfg, _list_character_asset_rel_paths(pdir, cfg))
                except Exception:
                    pass
            return True
        return False


def load_all_custom_fx_frames(pid: str) -> dict[str, np.ndarray]:
    out: dict[str, np.ndarray] = {}
    d = fx_frames_dir(pid)
    if not d.exists():
        return out
    for spec in FX_SPRITE_SPECS:
        k = spec["key"]
        fp = d / f"{k}.npy"
        if fp.exists():
            arr = np.load(fp).astype(np.uint8)
            if arr.shape == (spec["h"], spec["w"]):
                out[k] = arr
    return out


def get_project_fx_report(pid: str, pal_key: str = "p1") -> dict[str, Any]:
    """Return fx_config + live PNG previews & metadata for all 8 customizable FX slots."""
    data = load_project_json(pid)
    fxc = normalize_fx_config(data.get("fx_config"))
    pal = data.get("palettes", {}).get(pal_key, data["palettes"]["p1"])
    slots = []
    for spec in FX_SPRITE_SPECS:
        k = spec["key"]
        arr, is_custom = load_fx_frame_npy(pid, k, data=data)
        slots.append({
            "key": k,
            "name": spec["name"],
            "w": spec["w"],
            "h": spec["h"],
            "style": fxc["slot_styles"].get(k, fxc["global_style"]),
            "symmetry": fxc.get("slot_symmetry", {}).get(k, "none"),
            "is_custom": is_custom,
            "preview_b64": frame_to_png_b64(arr, pal),
        })
    return {
        "ok": True,
        "project_id": pid,
        "fx_config": fxc,
        "slots": slots,
    }


def delete_project(pid: str) -> bool:
    pdir = project_dir(pid)
    if not pdir.exists():
        return False
    shutil.rmtree(pdir)
    return True


def list_projects() -> list[dict[str, Any]]:
    p_root = get_projects_dir()
    p_root.mkdir(parents=True, exist_ok=True)
    out: list[dict[str, Any]] = []
    for sub in sorted(p_root.iterdir()):
        jp = sub / "character.json"
        if not sub.is_dir() or not jp.exists():
            continue
        try:
            d = json.loads(jp.read_text(encoding="utf-8"))
            pkind = d.get("project_kind", "original")
            vslot = d.get("vanilla_slot")
            fdir = sub / "frames"
            n_frames = len(list(fdir.glob("*.npy"))) if fdir.exists() else 0
            pal = d.get("palettes", {}).get("p1", DEFAULT_P1_PALETTE)
            portrait_b64 = ""
            pp = sub / "portrait.npy"
            if pp.exists():
                portrait_b64 = frame_to_png_b64(np.load(pp), pal)
            elif pkind == "vanilla_mod" and vslot is not None:
                try:
                    from .vanilla_decoder import get_vanilla_fighter_bundle
                    vb = get_vanilla_fighter_bundle(int(vslot))
                    n_frames = vb["n_meta"]
                    portrait_b64 = frame_to_png_b64(vb["portrait"], pal)
                except Exception:
                    n_frames = len(d.get("slot_to_frame", {}))
            rev_info = sync_project_revision(sub, d, _list_character_asset_rel_paths(sub, d))
            out.append({
                "id": sub.name,
                "project_kind": pkind,
                "vanilla_slot": vslot,
                "vanilla_skill_mode": d.get("vanilla_skill_mode"),
                "is_example": sub.name == "azure_fang" or bool(d.get("profile", {}).get("is_example", False)),
                "name": d.get("profile", {}).get("name", sub.name),
                "kanji": d.get("profile", {}).get("kanji", ""),
                "title": d.get("profile", {}).get("title", ""),
                "author": d.get("profile", {}).get("author", "Community"),
                "version": d.get("profile", {}).get("version", "1.0"),
                "n_frames": n_frames,
                "revision": rev_info["revision"],
                "updated_at": d.get("updated_at", ""),
                "portrait_b64": portrait_b64,
                "has_mod_report": (sub / "build" / "mod_report.json").exists(),
            })
        except Exception:
            continue
    return out


def create_original_demo_project(force: bool = False) -> dict[str, Any]:
    """Create the 100% original, IP-clean built-in Demo Fighter: 苍锋 (azure_fang)."""
    pid = "azure_fang"
    pdir = project_dir(pid)
    if (pdir / "character.json").exists() and not force:
        # Seamless upgrade: if existing azure_fang on disk predates Voice Studio, seed its 8 original voices!
        vdir = pdir / "voices"
        if not vdir.exists() or not any(vdir.glob("*.wav")):
            synthesize_default_voices(pid, only_empty=False)
        return load_project_json(pid)

    orig_rom = resolve_base_rom().read_bytes()
    bundle = generate_cangfeng_assets(orig_rom)

    pdir.mkdir(parents=True, exist_ok=True)
    fdir = pdir / "frames"
    if fdir.exists() and force:
        shutil.rmtree(fdir)
    fdir.mkdir(parents=True, exist_ok=True)

    for fname, arr in bundle["frames"].items():
        np.save(fdir / f"{fname}.npy", arr.astype(np.uint8))
    np.save(pdir / "portrait.npy", bundle["portrait"].astype(np.uint8))
    np.save(pdir / "kanji.npy", bundle["kanji"].astype(np.uint8))

    # Auto-fit official demo hitboxes directly to Cangfeng's real sprite pixels (S-grade baseline!)
    fitted_hbs, _ = autofit_project_hitboxes_data(bundle["data"], bundle["frames"])
    bundle["data"]["hitboxes"] = fitted_hbs

    vdir = pdir / "voices"
    if vdir.exists() and force:
        shutil.rmtree(vdir)
    vdir.mkdir(parents=True, exist_ok=True)
    for meta in VOICE_SLOTS:
        sl = meta["slot"]
        (vdir / f"{sl:02d}_{meta['key']}.wav").write_bytes(synthesize_original_slot_wav(sl))
    compile_project_voice_bank(vdir, bundle["data"].get("voices", default_voices_config()), pdir / "voice_bank.bin")

    save_project_json(pid, bundle["data"])
    return bundle["data"]


def list_starter_templates() -> list[dict[str, Any]]:
    """Return 100% copyright-free original starter templates available for creating a new fighter."""
    templates: list[dict[str, Any]] = [
        {
            "id": "minimal_4slot",
            "name": "🎯 精简 4 招特色骨架（推荐 · 防全家桶模板感）",
            "desc": "继承完整 192 动作 / 181 判定框与自然 30f 步态，但仅开启 4 个核心技能槽（禁用凑数回血/空弹），鼓励围绕 1 条独家机制做联动！",
        },
        {
            "id": "azure_fang",
            "name": "⚡ 原创 Demo「苍锋」全 7 槽骨架",
            "desc": "完整 77 帧示例与 7 招模块化原型框架，适合快速体验全量槽位后再逐一替换。",
        },
    ]
    if (project_dir("jinrai") / "character.json").exists():
        templates.append({
            "id": "jinrai",
            "name": "🐉 原创范例「迅雷 v2.0」Treasure 机制骨架",
            "desc": "内置三距可踢雷桩 + 连锁天雷 + 原生 $A300 弹刀当身 + 残影换线 + 四向遥控天雷龙/吃龙觉醒的 100% 原创 68000 机制骨架！",
        })
    templates.append({
        "id": "",
        "name": "📄 极简空白工程（1 张占位帧起步）",
        "desc": "最干净的 1 帧白纸骨架，适合已准备好完整精灵包的画师或 MUGEN/BOR 创作者。",
    })
    return templates


def create_new_project(
    pid_raw: str,
    *,
    name: str = "新角色",
    kanji: str = "新角",
    title: str = "社区原创斗士",
    author: str = "Community",
    clone_from: str | None = None,
) -> dict[str, Any]:
    """Create a brand-new Studio project (cloned from azure_fang / jinrai / minimal_4slot, or clean blank starter)."""
    pid = sanitize_project_id(pid_raw or name)
    pdir = project_dir(pid)
    if pdir.exists() and (pdir / "character.json").exists():
        raise FileExistsError(f"角色 ID '{pid}' 已存在，请换一个 ID")

    is_minimal_4 = (clone_from == "minimal_4slot")
    actual_clone = "azure_fang" if is_minimal_4 else clone_from
    if actual_clone == "azure_fang" and not (project_dir("azure_fang") / "character.json").exists():
        create_original_demo_project(force=False)

    if actual_clone and (project_dir(actual_clone) / "character.json").exists():
        src_dir = project_dir(actual_clone)
        shutil.copytree(src_dir, pdir, ignore=shutil.ignore_patterns("build", ".studio_meta", ".studio_write.lock"))
        data = load_project_json(pid)
        data["id"] = pid
        data["profile"]["name"] = name
        data["profile"]["kanji"] = kanji[:4]
        data["profile"]["title"] = title
        data["profile"]["author"] = author
        data["profile"]["version"] = "0.1"
        if is_minimal_4:
            # Upgrade walk cadence from 18f to authentic 30f Treasure pacing & disable 3 filler slots
            walk_kfs = data.get("animations", {}).get("5")
            if isinstance(walk_kfs, list) and len(walk_kfs) == 4 and sum(int(k.get("dur", 0)) for k in walk_kfs) < 22:
                for idx_w, dur_w in enumerate((7, 8, 7, 8)):
                    walk_kfs[idx_w]["dur"] = dur_w
            sks = data.get("skills") or {}
            for filler_k in ("air_barrage", "sky_strike", "fusion_heal"):
                if isinstance(sks.get(filler_k), dict):
                    sks[filler_k]["enabled"] = False
            data["profile"]["notes"] = "基于「精简 4 招特色骨架」创建：已校准 30f 自然步态并关闭 3 个凑数槽位，建议围绕 1 条核心规则机制设计联动招式。"
        np.save(pdir / "kanji.npy", render_kanji_nameplate_32x16(kanji))
        _ensure_voices_cfg(data)
        save_project_json(pid, data)
        return data

    orig_rom = resolve_base_rom().read_bytes()
    pdir.mkdir(parents=True, exist_ok=True)
    fdir = pdir / "frames"
    fdir.mkdir(parents=True, exist_ok=True)

    # Generate 1 clean neutral pose for blank starter
    bundle = generate_cangfeng_assets(orig_rom)
    starter = bundle["frames"]["idle_1"]
    np.save(fdir / "idle_1.npy", starter)

    slot_map = {str(s): "idle_1" for s in range(1, 156)}
    palettes = generate_alt_palettes(DEFAULT_P1_PALETTE)
    np.save(pdir / "portrait.npy", bundle["portrait"])
    np.save(pdir / "kanji.npy", render_kanji_nameplate_32x16(kanji))

    parsed_anim = parse_animation_table(orig_rom)
    hitboxes = parse_fighter_hitbox_table(orig_rom)
    diag = analyze_frame_vdp(starter)

    data = {
        "schema": "yyh-char-studio-v1",
        "project_kind": "original",
        "id": pid,
        "profile": {
            "name": name,
            "kanji": kanji[:4],
            "title": title,
            "author": author,
            "version": "0.1",
            "base_template": "slot4_parametric",
            "dizzy_threshold": 48,
            "has_voice_bank": False,
            "notes": "新建空白原创角色工程：可通过界面或 Agent REST API 批量导入动作帧并调整判定框与必杀技。",
        },
        "palettes": palettes,
        "slot_to_frame": slot_map,
        "frames_meta": {"idle_1": {"air": False, "tiles": diag["tiles"], "pieces": diag["pieces"], "edge_clipped": False}},
        "animations": parsed_anim["anims"],
        "hitboxes": hitboxes,
        "skills": default_skills_config(),
        "voices": default_voices_config(),
    }
    save_project_json(pid, data)
    return data


def _build_vanilla_default_skills(
    bundle: dict[str, Any],
    skill_mode: str = "hybrid",
    *,
    enable_demo_bonus: bool = False,
) -> dict[str, Any]:
    """Initialize modular 7-skill slots for a Vanilla Fighter Skill Mod using valid per-fighter animations
    and zero-conflict default commands (in `hybrid` mode, keeps 100% native moves untouched + 1 ready bonus skill!)."""
    sk = default_skills_config()
    choices = [int(c["id"]) for c in bundle.get("skill_anim_choices") or []]
    anims_map = bundle.get("animations") or {}
    # In Hybrid mode, avoid auto-binding to native hold-to-charge anims (dur==255, e.g. Yusuke Rei-Gun #164)
    # so native chargeable moves keep 100% authentic hold-charge behavior!
    if skill_mode == "hybrid":
        non_hold = [
            a for a in choices
            if not any(int(fr.get("dur", 1)) == 255 for fr in (anims_map.get(str(a)) or []))
        ]
        if non_hold:
            choices = non_hold
    valid_set = set(choices)
    gnd_pool = [a for a in choices if a >= 160] + [a for a in choices if 128 <= a < 144]
    air_pool = [a for a in choices if a in (172, 173, 174, 175, 148, 149, 144)] + gnd_pool
    fallback_gnd = gnd_pool[0] if gnd_pool else 130
    fallback_air = air_pool[0] if air_pool else fallback_gnd

    # Pick valid animation IDs actually present in this official fighter's ROM animation table
    def _pick_anim(pref: int, idx: int, *, is_air: bool = False) -> int:
        if pref in valid_set:
            return pref
        pool = air_pool if is_air else gnd_pool
        return pool[idx % len(pool)] if pool else (fallback_air if is_air else fallback_gnd)

    slot_anim_prefs = {
        "rush_combo": (160, 0, False),
        "ground_projectile": (164, 1, False),
        "air_barrage": (172, 0, True),
        "sky_strike": (166, 2, False),
        "blink_clones": (165, 3, False),
        "fusion_heal": (167, 4, False),
        "super_storm": (170, 5, False),
    }
    for k, (pref, idx, is_air) in slot_anim_prefs.items():
        sk[k]["anim_id"] = _pick_anim(pref, idx, is_air=is_air)

    if skill_mode == "vanilla":
        for v in sk.values():
            v["enabled"] = False
    elif skill_mode == "hybrid":
        # Zero-conflict command motions (NONE of the 11 official fighters use 632 / 33 / 236236 / charge_28 / air 214!)
        hybrid_cmds = {
            "rush_combo":        ("charge_28", "B", False, "rising_upper",    "新增·升龙破空斩"),
            "ground_projectile": ("632",       "B", bool(enable_demo_bonus), "projectile_beam", "新增·三向灵能散射"),
            "air_barrage":       ("214",       "B", False, "air_volley",      "新增·空中斜向弹幕"),
            "sky_strike":        ("33",        "B", False, "sky_pillar",      "新增·定点落柱天雷"),
            "blink_clones":      ("632",       "A", False, "blink_assault",   "新增·瞬身绕背夹击"),
            "fusion_heal":       ("33",        "A", False, "nova_burst",      "新增·周身气浪爆破"),
            "super_storm":       ("236236",    "A", False, "super_barrage",   "★ 新增·浮空齐射超杀"),
        }
        for k, (mot, btn, en, beh, nm) in hybrid_cmds.items():
            sk[k]["cmd_motion"] = mot
            sk[k]["cmd_button"] = btn
            sk[k]["enabled"] = en
            sk[k]["behavior"] = beh
            sk[k]["name"] = nm
            if k == "ground_projectile":
                sk[k]["shot_count"] = 3
                sk[k]["sp_cost"] = 14
                sk[k]["damage"] = 12
    return normalize_skills_commands(sk)


def create_vanilla_mod_project(
    pid_raw: str,
    vanilla_slot: int,
    *,
    name: str | None = None,
    title: str | None = None,
    author: str = "Community",
    skill_mode: str = "hybrid",
    base_rom_path: str | None = None,
    enable_demo_bonus: bool = False,
) -> dict[str, Any]:
    """Create a 100% IP-clean, zero-vanilla-asset Vanilla Fighter Skill/Balance Mod project.

    Reads the official fighter's animations, hitboxes, palettes, and physics live from the player's
    CRC32-verified Official ROM. Writes ONLY pure JSON (`character.json`) to disk — ZERO vanilla
    sprite PNGs, ZERO vanilla portraits, ZERO vanilla voices, ZERO ROM bytes!
    """
    from .vanilla_decoder import get_vanilla_fighter_bundle

    sl = int(vanilla_slot)
    mode = str(skill_mode or "hybrid").strip().lower()
    if mode not in ("vanilla", "hybrid", "replace"):
        mode = "hybrid"

    bundle = get_vanilla_fighter_bundle(sl, base_rom_path=base_rom_path)
    default_pid = f"mod_{bundle['name_en'].lower().replace(' ', '_')}"
    pid = sanitize_project_id(pid_raw or default_pid)
    pdir = project_dir(pid)
    if pdir.exists() and (pdir / "character.json").exists():
        raise FileExistsError(f"工程 ID '{pid}' 已存在，请换一个 ID")

    pdir.mkdir(parents=True, exist_ok=True)
    mode_lbl = {"vanilla": "平衡改版", "hybrid": "技能扩展", "replace": "招式重制"}[mode]
    eff_name = (name or "").strip() or f"{bundle['name_zh']}·{mode_lbl}"
    eff_title = (title or "").strip() or f"原版「{bundle['name_zh']}」技能与平衡 Mod（零原版素材）"

    data = {
        "schema": "yyh-char-studio-v1",
        "project_kind": "vanilla_mod",
        "vanilla_slot": sl,
        "vanilla_name_zh": bundle["name_zh"],
        "vanilla_name_en": bundle["name_en"],
        "vanilla_skill_mode": mode,
        "id": pid,
        "profile": {
            "name": eff_name,
            "kanji": bundle["name_zh"][:4],
            "title": eff_title,
            "author": author,
            "version": "0.1",
            "base_template": f"vanilla_slot_{sl}",
            "dizzy_threshold": bundle["physics"]["dizzy_threshold"],
            "has_voice_bank": False,
            "notes": (
                f"基于玩家本机官方 ROM 实时还原的原版「{bundle['name_zh']}」(Slot {sl}) 技能与平衡工程。"
                "本地工程与导出 .yyhchar 均不包含任何原版贴图、语音或 ROM 字节，仅保存纯技能/帧数/判定/物理配方。"
            ),
        },
        "physics": dict(bundle["physics"]),
        "palettes": bundle["palettes"],
        "slot_to_frame": dict(bundle["slot_to_frame"]),
        "frames_meta": {},
        "animations": bundle["animations"],
        "hitboxes": bundle["hitboxes"],
        "native_move_overrides": {"moves": {}, "fx_hitboxes": {}},
        "skills": _build_vanilla_default_skills(bundle, skill_mode=mode, enable_demo_bonus=enable_demo_bonus),
        "fx_config": default_fx_config(),
        "voices": default_voices_config(),
    }
    save_project_json(pid, data)
    return data


def project_voice_slot_specs(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Return slot specs for either an Original Character (8 fixed slots) or a Vanilla Mod (all N native ROM voice codes)."""
    if data.get("project_kind") == "vanilla_mod" and data.get("vanilla_slot") is not None:
        from .mod_patcher import ROM_FIGHTER_SLOTS
        vslot = int(data["vanilla_slot"])
        sinfo = ROM_FIGHTER_SLOTS.get(vslot)
        if sinfo:
            out: list[dict[str, Any]] = []
            for idx, vc in enumerate(sinfo["voice_codes"]):
                key = VOICE_SLOTS[idx]["key"] if idx < len(VOICE_SLOTS) else f"extra{idx}"
                out.append({
                    "slot": idx,
                    "key": key,
                    "voice_code": int(vc),
                    "code": f"0x{int(vc):02X}",
                    "name": f"原版轨 #{idx + 1}",
                    "trigger": f"原版 ROM 触发 (0x{int(vc):02X})",
                    "rec_sec": 0.90,
                    "filename": f"{idx:02d}_{key}.wav",
                })
            return out
    return [
        {**m, "filename": f"{m['slot']:02d}_{m['key']}.wav"}
        for m in VOICE_SLOTS
    ]


def _ensure_voices_cfg(data: dict[str, Any]) -> list[dict[str, Any]]:
    specs = project_voice_slot_specs(data)
    base_defaults = {int(d["slot"]): d for d in default_voices_config()}
    existing = {int(c["slot"]): c for c in (data.get("voices") or []) if isinstance(c, dict) and "slot" in c}
    merged: list[dict[str, Any]] = []
    for sp in specs:
        sl = int(sp["slot"])
        cur = dict(base_defaults.get(sl, {
            "slot": sl,
            "key": sp["key"],
            "label": sp["name"],
            "trim_start_ms": 0,
            "trim_end_ms": 0,
            "gain_db": 0.0,
            "pitch_semitones": 0.0,
            "pre_emphasis": 0.25,
            "auto_trim_silence": True,
        }))
        if sl in existing:
            cur.update(existing[sl])
        cur["slot"] = sl
        cur["key"] = sp["key"]
        merged.append(cur)
    data["voices"] = merged
    return merged


def _validate_voice_slot(slot: int, data: dict[str, Any] | None = None) -> dict[str, Any]:
    specs = project_voice_slot_specs(data) if data is not None else [
        {**m, "filename": f"{m['slot']:02d}_{m['key']}.wav"} for m in VOICE_SLOTS
    ]
    sl = int(slot)
    if sl < 0 or sl >= len(specs):
        raise ValueError(f"语音槽位索引 {sl} 超出范围 (0..{len(specs) - 1})")
    return specs[sl]


def get_project_voices_report(pid: str) -> dict[str, Any]:
    """Compile (or refresh) the project's Z80 Voice Bank and return full slot diagnostics.

    For Vanilla Fighter Mods, untouched slots are restored live in volatile RAM from the player's own
    Official ROM (ZERO vanilla audio bytes written to disk or exported in `.yyhchar`!).
    """
    pdir = project_dir(pid)
    data = load_project_json(pid)
    vcfg = _ensure_voices_cfg(data)
    vdir = pdir / "voices"
    vdir.mkdir(parents=True, exist_ok=True)

    if data.get("project_kind") == "vanilla_mod" and data.get("vanilla_slot") is not None:
        from .mod_patcher import ROM_FIGHTER_SLOTS
        from .vanilla_decoder import get_vanilla_fighter_bundle

        vslot = int(data["vanilla_slot"])
        sinfo = ROM_FIGHTER_SLOTS.get(vslot, {})
        specs = project_voice_slot_specs(data)
        native_voices: list[dict[str, Any]] = []
        rom_restored = False
        try:
            vb = get_vanilla_fighter_bundle(vslot)
            native_voices = list(vb.get("voices") or [])
            rom_restored = len(native_voices) > 0
        except Exception:
            native_voices = []

        # Never leave stale binary voice_bank.bin on disk for vanilla_mod (mod_patcher builds custom overrides dynamically)
        stale_vb = pdir / "voice_bank.bin"
        if stale_vb.exists():
            try:
                stale_vb.unlink()
            except Exception:
                pass

        bank_bytes, _slot_to_dir, custom_diags, trimmed_scale = compile_custom_voice_subset(vdir, specs, vcfg)
        custom_count = len(custom_diags)
        native_total_bytes = sum(int(nv.get("bytes", 0)) for nv in native_voices)
        slots_out: list[dict[str, Any]] = []
        for idx, sp in enumerate(specs):
            cfg = vcfg[idx]
            nv = native_voices[idx] if idx < len(native_voices) else {}
            is_custom = idx in custom_diags
            if is_custom:
                cd = custom_diags[idx]
                slots_out.append({
                    **sp,
                    "name": nv.get("name", sp["name"]),
                    "trigger": nv.get("trigger", sp["trigger"]),
                    "role_tag": nv.get("role_tag", "自定义替换"),
                    "label": cfg.get("label", nv.get("name", sp["name"])),
                    "trim_start_ms": cfg.get("trim_start_ms", 0),
                    "trim_end_ms": cfg.get("trim_end_ms", 0),
                    "gain_db": cfg.get("gain_db", 0.0),
                    "pitch_semitones": cfg.get("pitch_semitones", 0.0),
                    "pre_emphasis": cfg.get("pre_emphasis", 0.25),
                    "auto_trim_silence": cfg.get("auto_trim_silence", True),
                    "has_audio": True,
                    "source": "custom",
                    "is_custom": True,
                    "bytes": cd["bytes"],
                    "duration_s": cd["duration_s"],
                    "snr_db": cd["snr_db"],
                    "peaks": cd["peaks"],
                })
            else:
                has_rom = bool(nv and int(nv.get("bytes", 0)) > 0)
                slots_out.append({
                    **sp,
                    "name": nv.get("name", sp["name"]),
                    "trigger": nv.get("trigger", sp["trigger"]),
                    "role_tag": nv.get("role_tag", "原版语音"),
                    "label": nv.get("name", sp["name"]),
                    "trim_start_ms": 0,
                    "trim_end_ms": 0,
                    "gain_db": 0.0,
                    "pitch_semitones": 0.0,
                    "pre_emphasis": 0.25,
                    "auto_trim_silence": True,
                    "has_audio": has_rom,
                    "source": "vanilla_rom" if has_rom else "empty",
                    "is_custom": False,
                    "bytes": int(nv.get("bytes", 0)),
                    "duration_s": float(nv.get("duration_s", 0.0)),
                    "snr_db": None,
                    "peaks": nv.get("peaks", [0.0] * 48),
                })

        has_bank = custom_count > 0
        if data.get("profile", {}).get("has_voice_bank") != has_bank:
            data.setdefault("profile", {})["has_voice_bank"] = has_bank
            save_project_json(pid, data)
        return {
            "ok": True,
            "project_id": pid,
            "is_vanilla_mod": True,
            "vanilla_name": sinfo.get("name_zh", ""),
            "rom_restored": rom_restored,
            "has_bank": has_bank,
            "custom_override_count": custom_count,
            "native_total_bytes": native_total_bytes,
            "custom_bank_bytes": len(bank_bytes),
            "total_bytes": len(bank_bytes) if custom_count > 0 else native_total_bytes,
            "max_bytes": VOICE_MAX_BANK_BYTES,
            "usage_pct": round(len(bank_bytes) * 100.0 / VOICE_MAX_BANK_BYTES, 1) if custom_count > 0 else 0.0,
            "trimmed_scale": trimmed_scale,
            "slots": slots_out,
        }

    rep = compile_project_voice_bank(vdir, vcfg, pdir / "voice_bank.bin")
    has_bank = bool(rep.get("has_bank"))
    if data.get("profile", {}).get("has_voice_bank") != has_bank:
        data.setdefault("profile", {})["has_voice_bank"] = has_bank
        save_project_json(pid, data)
    rep["project_id"] = pid
    rep["is_vanilla_mod"] = False
    for s in rep.get("slots", []):
        s["source"] = "custom" if s.get("has_audio") else "empty"
        s["is_custom"] = bool(s.get("has_audio"))
    return rep


def _apply_voice_cfg_patch(slot_cfg: dict[str, Any], patch_cfg: dict[str, Any] | None) -> None:
    if not patch_cfg:
        return
    if "label" in patch_cfg and patch_cfg["label"] is not None:
        slot_cfg["label"] = str(patch_cfg["label"])[:48]
    if "trim_start_ms" in patch_cfg:
        slot_cfg["trim_start_ms"] = max(0, min(10000, int(float(patch_cfg["trim_start_ms"]))))
    if "trim_end_ms" in patch_cfg:
        slot_cfg["trim_end_ms"] = max(0, min(10000, int(float(patch_cfg["trim_end_ms"]))))
    if "gain_db" in patch_cfg:
        slot_cfg["gain_db"] = round(max(-18.0, min(18.0, float(patch_cfg["gain_db"]))), 1)
    if "pitch_semitones" in patch_cfg:
        slot_cfg["pitch_semitones"] = round(max(-12.0, min(12.0, float(patch_cfg["pitch_semitones"]))), 1)
    if "pre_emphasis" in patch_cfg:
        slot_cfg["pre_emphasis"] = round(max(0.0, min(0.5, float(patch_cfg["pre_emphasis"]))), 2)
    if "auto_trim_silence" in patch_cfg:
        slot_cfg["auto_trim_silence"] = bool(patch_cfg["auto_trim_silence"])


def save_voice_slot_wav(
    pid: str,
    slot: int,
    raw_audio_bytes: bytes,
    patch_cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Decode & normalize any uploaded WAV/audio into clean mono PCM16 WAV for `slot`, then rebuild Z80 bank."""
    pdir = project_dir(pid)
    with project_write_lock(pdir):
        data = load_project_json(pid)
        meta = _validate_voice_slot(slot, data)
        mono, sr = decode_audio_bytes_to_mono_f32(raw_audio_bytes)
        clean_wav = encode_mono_f32_to_wav_bytes(mono, sr=sr)

        vdir = pdir / "voices"
        vdir.mkdir(parents=True, exist_ok=True)
        atomic_write_bytes(vdir / meta["filename"], clean_wav)

        vcfg = _ensure_voices_cfg(data)
        _apply_voice_cfg_patch(vcfg[meta["slot"]], patch_cfg)
        data.setdefault("profile", {})["has_voice_bank"] = True
        save_project_json(pid, data)
    return get_project_voices_report(pid)


def update_voice_slot_config(pid: str, slot: int, patch_cfg: dict[str, Any]) -> dict[str, Any]:
    """Update non-destructive trim/pitch/gain/pre-emphasis/label settings for `slot` and recompile Z80 bank."""
    pdir = project_dir(pid)
    with project_write_lock(pdir):
        data = load_project_json(pid)
        meta = _validate_voice_slot(slot, data)
        vcfg = _ensure_voices_cfg(data)
        _apply_voice_cfg_patch(vcfg[meta["slot"]], patch_cfg)
        save_project_json(pid, data)
    return get_project_voices_report(pid)


def delete_voice_slot_wav(pid: str, slot: int) -> dict[str, Any]:
    """Remove the custom WAV file for `slot` (restoring authentic ROM voice on Vanilla Mods) and refresh."""
    pdir = project_dir(pid)
    with project_write_lock(pdir):
        data = load_project_json(pid)
        meta = _validate_voice_slot(slot, data)
        wp = pdir / "voices" / meta["filename"]
        if wp.exists():
            wp.unlink()
        sync_project_revision(pdir, data, _list_character_asset_rel_paths(pdir, data))
    return get_project_voices_report(pid)


def synthesize_default_voices(pid: str, only_empty: bool = False) -> dict[str, Any]:
    """Generate 100% original retro arcade vocal-formant + Qi-blade WAVs for empty or all project voice slots."""
    data = load_project_json(pid)
    specs = project_voice_slot_specs(data)
    pdir = project_dir(pid)
    vdir = pdir / "voices"
    vdir.mkdir(parents=True, exist_ok=True)
    for sp in specs:
        sl = int(sp["slot"])
        wp = vdir / sp["filename"]
        if only_empty and wp.exists():
            continue
        wp.write_bytes(synthesize_original_slot_wav(sl % len(VOICE_SLOTS)))
    _ensure_voices_cfg(data)
    data.setdefault("profile", {})["has_voice_bank"] = True
    save_project_json(pid, data)
    return get_project_voices_report(pid)


def get_voice_slot_preview_wav(pid: str, slot: int, mode: str = "dpcm") -> bytes:
    """Render live preview WAV bytes (`mode='dpcm'` authentic MD 4-bit DPCM, or `mode='raw'` 8kHz PCM).

    For Vanilla Fighter Mods, untouched slots decode strictly in volatile RAM from the player's own Official ROM!
    """
    data = load_project_json(pid)
    meta = _validate_voice_slot(slot, data)
    vcfg = _ensure_voices_cfg(data)
    vdir = project_dir(pid) / "voices"
    wp = vdir / meta["filename"]
    if wp.exists():
        return preview_slot_wav_bytes(vdir, vcfg[meta["slot"]], meta["slot"], mode=mode, wav_filename=meta["filename"])
    if data.get("project_kind") == "vanilla_mod" and data.get("vanilla_slot") is not None:
        from .vanilla_decoder import get_vanilla_fighter_bundle
        vb = get_vanilla_fighter_bundle(int(data["vanilla_slot"]))
        nvoices = vb.get("voices") or []
        sl = meta["slot"]
        if 0 <= sl < len(nvoices) and nvoices[sl].get("dpcm_bytes"):
            pcm = decode_dpcm_4bit(nvoices[sl]["dpcm_bytes"])
            return encode_mono_f32_to_wav_bytes(pcm, sr=VOICE_TARGET_SR)
    raise FileNotFoundError(f"语音槽位 #{slot} ({meta['name']}) 尚未上传音频")


def _load_all_project_frames(pid: str) -> dict[str, np.ndarray]:
    data = load_project_json(pid)
    if data.get("project_kind") == "vanilla_mod" and data.get("vanilla_slot") is not None:
        from .vanilla_decoder import get_vanilla_fighter_bundle
        vb = get_vanilla_fighter_bundle(int(data["vanilla_slot"]))
        return {k: v.copy() for k, v in vb["frames"].items()}
    fdir = project_dir(pid) / "frames"
    if not fdir.exists():
        return {}
    return {p.stem: np.load(p).astype(np.uint8) for p in sorted(fdir.glob("*.npy"))}


def transform_project_frame(
    pid: str,
    fname: str,
    *,
    scale: float = 1.0,
    dx: int = 0,
    dy: int = 0,
    align_mode: str = "none",
    flip_x: bool = False,
    anchor: str = "foot",
    target_height: int | None = None,
    max_tiles: int | None = None,
) -> dict[str, Any]:
    """Scale, shift, flip, and/or align a single sprite frame in `pid` and persist it immediately."""
    arr = load_frame_npy(pid, fname)
    new_arr, diag = transform_indexed_frame(
        arr,
        scale=scale,
        dx=dx,
        dy=dy,
        align_mode=align_mode,
        flip_x=flip_x,
        anchor=anchor,
        target_height=target_height,
        max_tiles=max_tiles,
    )
    save_frame_npy(pid, fname, new_arr)
    cur = load_project_json(pid)
    cur.setdefault("frames_meta", {}).setdefault(fname, {})
    cur["frames_meta"][fname].update({
        "tiles": diag["tiles"],
        "pieces": diag["pieces"],
        "edge_clipped": diag["edge_clipped"],
    })
    save_project_json(pid, cur)
    return {
        "ok": True,
        "name": fname,
        "pixels_b64": base64.b64encode(new_arr.tobytes()).decode("ascii"),
        "diag": diag,
    }


def normalize_project_frames(
    pid: str,
    *,
    target_stand_height: int | None = None,
    fix_scale_outliers: bool = True,
    max_tiles_per_frame: int = MAX_TILES_SAFE,
    also_autofit_hitboxes: bool = False,
) -> dict[str, Any]:
    """Batch-normalize alignment (X=56, Y=78) & scale consistency across all frames in `pid`."""
    cur = load_project_json(pid)
    frames_dict = _load_all_project_frames(pid)
    updated, rep = normalize_project_frames_dict(
        cur,
        frames_dict,
        target_stand_height=target_stand_height,
        fix_scale_outliers=fix_scale_outliers,
        max_tiles_per_frame=max_tiles_per_frame,
    )
    for fn, arr in updated.items():
        save_frame_npy(pid, fn, arr)
        d = analyze_frame_vdp(arr)
        cur.setdefault("frames_meta", {}).setdefault(fn, {})
        cur["frames_meta"][fn].update({
            "tiles": d["tiles"],
            "pieces": d["pieces"],
            "edge_clipped": d["edge_clipped"],
        })
    if also_autofit_hitboxes:
        fitted_hbs, hrep = autofit_project_hitboxes_data(cur, updated)
        cur["hitboxes"] = fitted_hbs
        rep["hitboxes_autofit"] = hrep
    save_project_json(pid, cur)
    rep["project_id"] = pid
    return rep


def scale_all_project_frames(
    pid: str,
    *,
    scale_factor: float | None = None,
    target_stand_height: int | None = None,
    max_tiles_per_frame: int = MAX_TILES_SAFE,
    also_autofit_hitboxes: bool = True,
) -> dict[str, Any]:
    """Proportionally rescale EVERY sprite frame in an Original Fighter project and resync all 181 hitboxes."""
    cur = load_project_json(pid)
    if cur.get("project_kind") == "vanilla_mod":
        raise ValueError("原版角色技能 Mod 直读官方 ROM 精灵，不支持全帧缩放")
    frames_dict = _load_all_project_frames(pid)
    updated, rep = scale_all_frames_data(
        cur,
        frames_dict,
        scale_factor=scale_factor,
        target_stand_height=target_stand_height,
        max_tiles_per_frame=max_tiles_per_frame,
    )
    for fn, arr in updated.items():
        save_frame_npy(pid, fn, arr)
        d = analyze_frame_vdp(arr)
        cur.setdefault("frames_meta", {}).setdefault(fn, {})
        cur["frames_meta"][fn].update({
            "tiles": d["tiles"],
            "pieces": d["pieces"],
            "edge_clipped": d["edge_clipped"],
        })
    if also_autofit_hitboxes:
        fitted_hbs, hrep = autofit_project_hitboxes_data(cur, updated)
        cur["hitboxes"] = fitted_hbs
        rep["hitboxes_autofit"] = hrep
    save_project_json(pid, cur)
    rep["project_id"] = pid
    return rep


def autofit_project_hitboxes(
    pid: str,
    *,
    hb_ids: list[int] | None = None,
    layers: list[str] | set[str] | None = None,
) -> dict[str, Any]:
    """Pixel-driven auto-fit for one, selected, or all 181 hitbox entries in `pid`."""
    cur = load_project_json(pid)
    frames_dict = _load_all_project_frames(pid)
    layer_set = {str(x).lower() for x in layers} if layers is not None else None
    fitted_hbs, rep = autofit_project_hitboxes_data(cur, frames_dict, hb_ids=hb_ids, layers=layer_set)
    cur["hitboxes"] = fitted_hbs
    save_project_json(pid, cur)
    rep["project_id"] = pid
    if hb_ids is not None and len(hb_ids) == 1 and 0 <= int(hb_ids[0]) < len(fitted_hbs):
        rep["hitbox"] = fitted_hbs[int(hb_ids[0])]
    else:
        rep["hitboxes"] = fitted_hbs
    return rep


def get_project_quality_audit(pid: str) -> dict[str, Any]:
    """Run quantitative 0..100 quality audit (alignment, scale consistency, hitbox-to-sprite fit, VDP, audio)."""
    pdir = project_dir(pid)
    data = load_project_json(pid)
    if data.get("project_kind") == "vanilla_mod":
        from .mod_patcher import ROM_FIGHTER_SLOTS
        from .skill_forge import lint_project_skills
        from .vanilla_decoder import get_vanilla_fighter_bundle

        vslot = int(data.get("vanilla_slot", 3))
        smode = str(data.get("vanilla_skill_mode") or "hybrid")
        skills = normalize_skills_commands(data.get("skills"))
        cfls = [c for c in detect_skill_command_conflicts(skills) if c.get("severity") == "warning"] if smode != "vanilla" else []
        hard_errors: list[str] = []
        advisory: list[str] = [c["message"] for c in cfls]
        sf_lints = lint_project_skills(data)
        for li in sf_lints:
            if li.get("severity") == "error":
                hard_errors.append(li["message"])
            else:
                advisory.append(li["message"])
        if vslot not in ROM_FIGHTER_SLOTS:
            hard_errors.append(f"无效的原版槽位 vanilla_slot={vslot}")
        if not data.get("hitboxes"):
            hard_errors.append("缺少判定框表 (hitboxes)")

        changed_anims: list[str] = []
        changed_physics = False
        changed_hitboxes = False
        try:
            vb = get_vanilla_fighter_bundle(vslot)
            orig_anims = vb.get("animations") or {}
            changed_anims = [str(aid) for aid, kfs in (data.get("animations") or {}).items() if orig_anims.get(aid) != kfs]
            changed_physics = bool(data.get("physics") and data.get("physics") != vb.get("physics"))
            changed_hitboxes = bool(data.get("hitboxes") and data.get("hitboxes") != vb.get("hitboxes"))
        except Exception:
            pass

        enabled_skills = [k for k, v in skills.items() if isinstance(v, dict) and v.get("enabled", True)]
        nmo = data.get("native_move_overrides") or {}
        native_override_cnt = len(nmo.get("moves") or {}) + len(nmo.get("fx_hitboxes") or {})

        # Honest technical diagnostic score over APPLICABLE dimensions only (no fake 100s on uncomputed pixel dims!)
        tech_score = max(0, 100 - len(hard_errors) * 35 - min(15, len(advisory) * 5))
        grade = "S" if tech_score >= 95 and not hard_errors else ("A" if tech_score >= 85 and not hard_errors else "B")
        return {
            "ok": len(hard_errors) == 0,
            "project_id": pid,
            "project_kind": "vanilla_mod",
            "score": tech_score,
            "score_scope": "vanilla_technical_diagnostic",
            "grade": grade,
            "scores": {
                "vdp_budget": None,
                "alignment": None,
                "scale_consistency": None,
                "hitbox_fit": None,
                "skills_audio": max(60, 100 - len(advisory) * 10),
            },
            "dimension_status": {
                "vdp_budget": "not_applicable",
                "alignment": "not_applicable",
                "scale_consistency": "not_applicable",
                "hitbox_fit": "not_applicable" if not changed_hitboxes else "checked_vanilla_table",
                "skills_audio": "pass" if not hard_errors else "fail",
            },
            "metrics": {
                "vanilla_slot": vslot,
                "vanilla_name": ROM_FIGHTER_SLOTS.get(vslot, {}).get("name_zh", str(vslot)),
                "vanilla_skill_mode": smode,
                "zero_vanilla_assets_on_disk": not (pdir / "frames").exists(),
                "changed_animations_count": len(changed_anims),
                "changed_animations": changed_anims[:20],
                "all_changed_animations": [int(x) for x in changed_anims if str(x).isdigit()],
                "changed_physics": changed_physics,
                "changed_hitboxes": changed_hitboxes,
                "native_move_overrides_count": native_override_cnt,
                "enabled_skill_count": len(enabled_skills) if smode != "vanilla" else 0,
                "avg_hurtbox_coverage_pct": None,
                "avg_pushbox_dx_px": None,
            },
            "hard_errors": hard_errors,
            "advisory_warnings": advisory,
            "skill_lint_issues": sf_lints,
        }
    frames_dict = _load_all_project_frames(pid)
    vdir = pdir / "voices"
    v_filled = sum(1 for m in VOICE_SLOTS if (vdir / f"{m['slot']:02d}_{m['key']}.wav").exists())
    vb_path = pdir / "voice_bank.bin"
    vb_bytes = vb_path.stat().st_size if vb_path.exists() else 0
    qa = audit_project_quality(
        pid,
        data,
        frames_dict,
        voice_slots_filled=v_filled,
        voice_bank_bytes=vb_bytes,
        has_portrait=(pdir / "portrait.npy").exists(),
        has_kanji=(pdir / "kanji.npy").exists(),
    )
    from .skill_forge import lint_project_skills
    sf_lints = lint_project_skills(data)
    for li in sf_lints:
        if li.get("severity") == "error":
            qa["hard_errors"].append(li["message"])
            qa["ok"] = False
        else:
            qa["advisory_warnings"].append(li["message"])
    qa["skill_lint_issues"] = sf_lints
    return qa


def validate_project(pid: str) -> dict[str, Any]:
    """Run comprehensive Mega Drive hardware + fighting-game quality validation (strict Agent self-healing gate!)."""
    pdir = project_dir(pid)
    data = load_project_json(pid)
    if data.get("project_kind") == "vanilla_mod":
        from .mod_patcher import ROM_FIGHTER_SLOTS
        errors: list[str] = []
        warnings: list[str] = []
        vslot = int(data.get("vanilla_slot", -1))
        smode = str(data.get("vanilla_skill_mode") or "hybrid")
        if vslot not in ROM_FIGHTER_SLOTS:
            errors.append(f"无效的原版角色槽位 vanilla_slot={vslot}")
        if (pdir / "frames").exists() and any((pdir / "frames").glob("*.npy")):
            warnings.append("原版技能 Mod 工程目录下存在本地 frames/*.npy，导出 .yyhchar 时将自动忽略以保证零原版素材合规。")
        if smode != "vanilla":
            for cfl in detect_skill_command_conflicts(data.get("skills")):
                if cfl.get("severity") == "warning":
                    warnings.append(cfl["message"])
        qa = get_project_quality_audit(pid)
        errors.extend(qa["hard_errors"])
        return {
            "ok": len(errors) == 0,
            "project_id": pid,
            "project_kind": "vanilla_mod",
            "quality_score": qa["score"],
            "quality_grade": qa["grade"],
            "quality_scores": qa["scores"],
            "quality_metrics": qa["metrics"],
            "errors": errors,
            "warnings": warnings,
            "stats": {
                "disk_frames": 0,
                "used_frames": len(data.get("slot_to_frame", {})),
                "total_tiles": 0,
                "max_bank_tiles": MAX_BANK_TILES,
                "bank_kb": 0.0,
                "max_frame_tiles": 0,
                "animations_count": len(data.get("animations", {})),
                "hitboxes_count": len(data.get("hitboxes", [])),
                "voice_slots_filled": len(ROM_FIGHTER_SLOTS.get(vslot, {}).get("voice_codes", ())),
                "voice_bank_bytes": 0,
                "voice_max_bytes": VOICE_MAX_BANK_BYTES,
            },
        }
    errors: list[str] = []
    warnings: list[str] = []

    fdir = pdir / "frames"
    disk_frames = {p.stem for p in fdir.glob("*.npy")} if fdir.exists() else set()
    slot_map: dict[str, str] = data.get("slot_to_frame", {})
    used_frames = sorted(set(v for v in slot_map.values() if v))

    missing_frames = [fn for fn in used_frames if fn not in disk_frames]
    if missing_frames:
        errors.append(f"槽位引用了不存在的帧文件: {missing_frames[:8]}")

    total_tiles = 0
    max_frame_tiles = 0
    over_safe: list[str] = []
    over_hard: list[str] = []
    clipped: list[str] = []
    loaded_frames: dict[str, np.ndarray] = {}
    for fn in used_frames:
        if fn not in disk_frames:
            continue
        arr = load_frame_npy(pid, fn)
        loaded_frames[fn] = arr
        d = analyze_frame_vdp(arr)
        total_tiles += d["tiles"]
        max_frame_tiles = max(max_frame_tiles, d["tiles"])
        if d["over_safe_cap"]:
            over_safe.append(f"{fn}({d['tiles']}t)")
        if d["over_hard_cap"]:
            over_hard.append(f"{fn}({d['tiles']}t)")
        if d["edge_clipped"]:
            clipped.append(fn)

    if total_tiles > MAX_BANK_TILES:
        errors.append(f"总瓦片数 {total_tiles} 超出 128KB 硬上限 ({MAX_BANK_TILES})")
    if over_hard:
        warnings.append(f"以下帧超过 60t 硬上限将被裁剪: {over_hard[:8]}")
    elif over_safe:
        warnings.append(f"以下帧超过 56t 建议上限: {over_safe[:8]}")
    if clipped:
        warnings.append(f"以下帧像素紧贴画布边缘: {clipped[:8]}")

    # Check HUD palette safety on p1 (index 0,1 black, index 2 white)
    p1 = data.get("palettes", {}).get("p1", [])
    if len(p1) == 16:
        if p1[2] != [238, 238, 238]:
            warnings.append("1P 调色板 Index #2 不是纯白 (238,238,238)，可能影响原版 HUD 边框文字色彩")

    # Check custom special-move command conflicts
    cmd_conflicts = detect_skill_command_conflicts(data.get("skills"))
    for cfl in cmd_conflicts:
        if cfl.get("severity") == "warning":
            warnings.append(cfl["message"])

    # Check Z80 Voice Bank stats
    vdir = pdir / "voices"
    voice_slots_filled = sum(
        1 for m in VOICE_SLOTS if (vdir / f"{m['slot']:02d}_{m['key']}.wav").exists()
    )
    vb_path = pdir / "voice_bank.bin"
    voice_bank_bytes = vb_path.stat().st_size if vb_path.exists() else 0
    if voice_bank_bytes > VOICE_MAX_BANK_BYTES:
        errors.append(f"Z80 语音库 {voice_bank_bytes} B 超出 32KB 上限 ({VOICE_MAX_BANK_BYTES})")

    # Run quantitative alignment, scale-consistency & hitbox-to-sprite quality gate!
    qa = audit_project_quality(
        pid,
        data,
        loaded_frames,
        voice_slots_filled=voice_slots_filled,
        voice_bank_bytes=voice_bank_bytes,
        has_portrait=(pdir / "portrait.npy").exists(),
        has_kanji=(pdir / "kanji.npy").exists(),
    )
    errors.extend(qa["hard_errors"])
    warnings.extend(qa["advisory_warnings"])

    return {
        "ok": len(errors) == 0,
        "project_id": pid,
        "quality_score": qa["score"],
        "quality_grade": qa["grade"],
        "quality_scores": qa["scores"],
        "quality_metrics": qa["metrics"],
        "errors": errors,
        "warnings": warnings,
        "stats": {
            "disk_frames": len(disk_frames),
            "used_frames": len(used_frames),
            "total_tiles": total_tiles,
            "max_bank_tiles": MAX_BANK_TILES,
            "bank_kb": round(total_tiles * 32 / 1024.0, 1),
            "max_frame_tiles": max_frame_tiles,
            "animations_count": len(data.get("animations", {})),
            "hitboxes_count": len(data.get("hitboxes", [])),
            "voice_slots_filled": voice_slots_filled,
            "voice_bank_bytes": voice_bank_bytes,
            "voice_max_bytes": VOICE_MAX_BANK_BYTES,
        },
    }


def compute_anim_frame_data(frames: list[dict[str, Any]], hitboxes: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute human & agent friendly Startup / Active / Recovery / Total / MaxDamage stats for an animation."""
    total = 0
    first_atk = -1
    last_atk = -1
    active = 0
    max_dmg = 0
    for fr in frames:
        dur = 8 if fr.get("dur") == 255 else max(1, int(fr.get("dur", 1)))
        hbs = int(fr.get("hb_slot", 0))
        hb = hitboxes[hbs] if 0 <= hbs < len(hitboxes) else None
        if hb and hb.get("attack_boxes"):
            if first_atk < 0:
                first_atk = total + 1
            last_atk = total + dur
            active += dur
            if hb.get("attack_hdr"):
                max_dmg = max(max_dmg, int(hb["attack_hdr"].get("damage", 0)))
        total += dur
    return {
        "keyframes": len(frames),
        "total_frames": total,
        "startup": first_atk if first_atk > 0 else None,
        "active": active if active > 0 else None,
        "recovery": (total - last_atk) if (first_atk > 0 and last_atk < total) else None,
        "max_damage": max_dmg,
    }


def render_contact_sheet_png(pid: str, pal_key: str = "p1", cols: int = 8) -> bytes:
    """Render a crisp labeled contact sheet PNG of all frames in a project (great for Vision Agents!)."""
    data = load_project_json(pid)
    pal = data.get("palettes", {}).get(pal_key, data["palettes"]["p1"])
    if data.get("project_kind") == "vanilla_mod" and data.get("vanilla_slot") is not None:
        from .vanilla_decoder import get_vanilla_fighter_bundle
        vb = get_vanilla_fighter_bundle(int(data["vanilla_slot"]))
        names = [fn for fn in sorted(vb["frames"].keys()) if np.any(vb["frames"][fn] > 0)][:64]
    else:
        fdir = project_dir(pid) / "frames"
        names = sorted(p.stem for p in fdir.glob("*.npy")) if fdir.exists() else []
    if not names:
        im = Image.new("RGB", (256, 64), (16, 20, 36))
        bio = io.BytesIO(); im.save(bio, format="PNG")
        return bio.getvalue()

    cw, ch = 120, 134
    rows = (len(names) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cw + 12, rows * ch + 36), (12, 16, 28))
    dr = ImageDraw.Draw(sheet)
    f_title = _load_ui_font(13)
    f_lbl = _load_ui_font(10)
    dr.text((10, 8), f"{data['profile'].get('name', pid)} — {len(names)} frames ({pal_key.upper()})", fill=(230, 240, 255), font=f_title)
    for i, fn in enumerate(names):
        r, c = divmod(i, cols)
        ox, oy = 6 + c * cw, 32 + r * ch
        dr.rectangle([ox + 2, oy + 2, ox + cw - 3, oy + ch - 3], fill=(20, 26, 44), outline=(50, 68, 108))
        arr = load_frame_npy(pid, fn)
        d = analyze_frame_vdp(arr)
        rgba = indexed_to_rgba(arr, pal)
        sheet.paste(rgba, (ox + 4, oy + 4), rgba)
        # Draw subtle ground line
        dr.line([(ox + 4, oy + 4 + CANVAS_GROUND_Y), (ox + 4 + CANVAS_W, oy + 4 + CANVAS_GROUND_Y)], fill=(40, 160, 110))
        tcol = (248, 113, 113) if d["tiles"] > 60 else ((251, 191, 36) if d["tiles"] > 56 else (110, 231, 183))
        dr.text((ox + 6, oy + ch - 17), f"{fn[:12]} {d['tiles']}t", fill=tcol, font=f_lbl)
    bio = io.BytesIO()
    sheet.save(bio, format="PNG")
    return bio.getvalue()
def render_anim_sheet_png(pid: str, anim_id: str, pal_key: str = "p1", draw_boxes: bool = True, scale: int = 2) -> bytes:
    """Render a strip PNG of an animation's keyframes with Hitboxes/Hurtboxes overlaid (for Vision Agents!)."""
    data = load_project_json(pid)
    pal = data.get("palettes", {}).get(pal_key, data["palettes"]["p1"])
    frames = data.get("animations", {}).get(str(anim_id), [])
    hbs = data.get("hitboxes", [])
    slot_map = data.get("slot_to_frame", {})
    if not frames:
        raise ValueError(f"动画 #{anim_id} 不存在或为空")

    cw, ch = CANVAS_W * scale + 12, CANVAS_H * scale + 34
    sheet = Image.new("RGB", (max(1, len(frames)) * cw + 12, ch + 30), (12, 16, 28))
    dr = ImageDraw.Draw(sheet, "RGBA")
    f_title = _load_ui_font(13)
    f_lbl = _load_ui_font(11)
    cat = ANIM_META_BY_ID.get(int(anim_id), {})
    title = cat.get("name", f"Anim #{anim_id}")
    # Prefer live project skill name/input if this animation ID is bound to a modular special move
    for sk in (data.get("skills") or {}).values():
        if isinstance(sk, dict) and int(sk.get("anim_id", -1)) == int(anim_id):
            sk_name = str(sk.get("name") or "").strip()
            sk_in = str(sk.get("input") or "").strip()
            if sk_name:
                title = f"{sk_name} ({sk_in})" if sk_in else sk_name
            break
    fd = compute_anim_frame_data(frames, hbs)
    dr.text(
        (10, 6),
        f"#{anim_id} {title} | total={fd['total_frames']}f startup={fd['startup']} active={fd['active']} dmg={fd['max_damage']}",
        fill=(230, 240, 255),
        font=f_title,
    )

    for idx, fr in enumerate(frames):
        ox, oy = 6 + idx * cw, 28
        dr.rectangle([ox + 2, oy + 2, ox + cw - 3, oy + ch - 3], fill=(16, 22, 38), outline=(56, 74, 118))
        hbs_id = int(fr.get("hb_slot", 0))
        hb = hbs[hbs_id] if 0 <= hbs_id < len(hbs) else None
        mslot = hb["meta_slot"] if hb else hbs_id
        fn = slot_map.get(str(mslot), "idle_1")
        arr = load_frame_npy(pid, fn)
        rgba = indexed_to_rgba(arr, pal).resize((CANVAS_W * scale, CANVAS_H * scale), Image.NEAREST)
        sx0, sy0 = ox + 6, oy + 6
        sdx = int(fr.get("dx", 0)) * scale
        sdy = (int(fr.get("dy", -16)) + 16) * scale
        # Clip shifted sprite cleanly into the tile viewport
        tile_layer = Image.new("RGBA", (CANVAS_W * scale, CANVAS_H * scale), (0, 0, 0, 0))
        tile_layer.paste(rgba, (sdx, sdy), rgba)
        sheet.paste(tile_layer, (sx0, sy0), tile_layer)
        dr.line([(sx0 + CANVAS_CENTER_X * scale, sy0), (sx0 + CANVAS_CENTER_X * scale, sy0 + CANVAS_H * scale)], fill=(148, 163, 184, 70))
        dr.line([(sx0, sy0 + CANVAS_GROUND_Y * scale), (sx0 + CANVAS_W * scale, sy0 + CANVAS_GROUND_Y * scale)], fill=(52, 211, 153, 150))

        if draw_boxes and hb:
            def draw_bx(bx: dict[str, int], outline: tuple[int, int, int, int], fill: tuple[int, int, int, int]) -> None:
                cx = CANVAS_CENTER_X + int(fr.get("dx", 0)) + int(bx["cx"])
                cy = CANVAS_GROUND_Y + (int(fr.get("dy", -16)) + 16) + int(bx["cy"])
                hw, hh = int(bx["hw"]), int(bx["hh"])
                dr.rectangle(
                    [sx0 + (cx - hw) * scale, sy0 + (cy - hh) * scale, sx0 + (cx + hw) * scale, sy0 + (cy + hh) * scale],
                    fill=fill, outline=outline, width=2,
                )
            if hb.get("pushbox"):
                draw_bx(hb["pushbox"], (52, 211, 153, 220), (52, 211, 153, 40))
            for bx in hb.get("hurtboxes") or []:
                draw_bx(bx, (56, 189, 248, 220), (56, 189, 248, 50))
            for bx in hb.get("guard_boxes") or []:
                draw_bx(bx, (245, 158, 11, 200), (245, 158, 11, 35))
            for bx in hb.get("attack_boxes") or []:
                draw_bx(bx, (244, 63, 94, 240), (244, 63, 94, 80))

        dr.text((ox + 8, oy + ch - 22), f"F{idx} {fr['dur']}f hb#{hbs_id} ({fn})", fill=(210, 225, 250))

    bio = io.BytesIO()
    sheet.save(bio, format="PNG")
    return bio.getvalue()


def build_animation_visual_compare(
    pid: str,
    anim_id: int | str,
    *,
    mode: str = "vanilla",
    snapshot_id: str | None = None,
    scale: int = 2,
) -> dict[str, Any]:
    """Build synchronized side-by-side frame arrays for visual playback compare (L04).

    Honesty guarantees:
      - If real runtime burst PNGs exist on disk for BOTH sides (`build/compare_anim_{aid}_{rev}/`),
        returns `source_kind="native_runtime"`, `is_runtime_footage=True`.
      - Otherwise builds exact tick-expanded editor sprite+hitbox frames (`source_kind="editor_preview_not_runtime"`,
        `is_runtime_footage=False`) with an explicit notice that this is an editor preview rather than emulator capture.
      - If the requested comparison baseline (e.g. `prev_snapshot`) is missing, sets `left_available=False` and
        NEVER copies `current` onto the left side to fake a comparison!
    """
    from PIL import ImageDraw
    from .storage_core import load_snapshot_config_json

    aid = str(int(anim_id))
    cur = load_project_json(pid)
    pdir = project_dir(pid)
    cur_rev = get_project_revision(pid, cur)["revision"]
    is_vanilla = cur.get("project_kind") == "vanilla_mod" and cur.get("vanilla_slot") is not None
    pal = cur.get("palettes", {}).get("p1", DEFAULT_P1_PALETTE)
    sc = max(1, min(3, int(scale)))

    # 1. Check for real runtime burst captures from calibrated-compare for `mode == "vanilla"`
    cmp_dir = pdir / "build" / f"compare_anim_{aid}_{cur_rev}"
    if mode == "vanilla" and cmp_dir.is_dir():
        base_burst = sorted((cmp_dir / "baseline").glob(f"cmp_{aid}_whiff_seq_*.png"))
        cand_burst = sorted((cmp_dir / "candidate").glob(f"cmp_{aid}_whiff_seq_*.png"))
        if base_burst and cand_burst:
            cmp_data = compute_animation_comparison(pid, aid)
            left_rec_end = int((cmp_data.get("baseline") or {}).get("total_frames") or len(base_burst))
            right_rec_end = int((cmp_data.get("current") or {}).get("total_frames") or len(cand_burst))
            return {
                "ok": True,
                "project_id": pid,
                "anim_id": int(aid),
                "mode": mode,
                "source_kind": "native_runtime",
                "source_label": "实机核心逐帧录像 (native_libretro)",
                "is_runtime_footage": True,
                "notice": "",
                "left_available": True,
                "right_available": True,
                "left_label": cmp_data.get("baseline_label") or "原版 ROM 实机",
                "left_revision": "vanilla_rom",
                "left_total_ticks": len(base_burst),
                "left_recovery_end_tick": min(len(base_burst), left_rec_end),
                "left_frames": [
                    {"tick": i, "img_b64": base64.b64encode(p.read_bytes()).decode("ascii")}
                    for i, p in enumerate(base_burst[:64])
                ],
                "right_label": f"当前版本 ({cur_rev})",
                "right_revision": cur_rev,
                "right_total_ticks": len(cand_burst),
                "right_recovery_end_tick": min(len(cand_burst), right_rec_end),
                "right_frames": [
                    {"tick": i, "img_b64": base64.b64encode(p.read_bytes()).decode("ascii")}
                    for i, p in enumerate(cand_burst[:64])
                ],
            }

    # 2. Editor keyframe-expanded preview (honestly labeled `editor_preview_not_runtime`)
    vanilla_bundle = None
    if is_vanilla:
        try:
            from .vanilla_decoder import get_vanilla_fighter_bundle
            vanilla_bundle = get_vanilla_fighter_bundle(int(cur["vanilla_slot"]))
        except Exception:
            vanilla_bundle = None

    def _load_sprite_arr(cfg_obj: dict[str, Any], fn: str, hb_slot_idx: int) -> np.ndarray:
        if is_vanilla and vanilla_bundle is not None:
            vframes = vanilla_bundle.get("frames") or {}
            if fn in vframes:
                return vframes[fn]
            # Fallback by meta_slot
            hbs_l = cfg_obj.get("hitboxes") or []
            ms = hbs_l[hb_slot_idx].get("meta_slot", hb_slot_idx) if 0 <= hb_slot_idx < len(hbs_l) else hb_slot_idx
            vfn = (vanilla_bundle.get("slot_to_frame") or {}).get(str(ms), "")
            if vfn in vframes:
                return vframes[vfn]
            return next(iter(vframes.values()), np.zeros((CANVAS_H, CANVAS_W), dtype=np.uint8))
        return load_frame_npy(pid, fn)

    def _render_side_frames(cfg_obj: dict[str, Any], kfs: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        hbs_l = cfg_obj.get("hitboxes") or []
        smap = cfg_obj.get("slot_to_frame") or {}
        fd = compute_anim_frame_data(kfs, hbs_l)
        startup = fd.get("startup")
        active = fd.get("active")
        kf_png_cache: dict[int, str] = {}
        w_out, h_out = CANVAS_W * sc, CANVAS_H * sc
        for ki, fr in enumerate(kfs):
            hbi = int(fr.get("hb_slot", 0))
            hb = hbs_l[hbi] if 0 <= hbi < len(hbs_l) else None
            ms = hb.get("meta_slot", hbi) if hb else hbi
            fn = smap.get(str(ms), "idle_1")
            arr = _load_sprite_arr(cfg_obj, fn, hbi)
            bg = Image.new("RGBA", (w_out, h_out), (14, 19, 32, 255))
            rgba = indexed_to_rgba(arr, pal).resize((w_out, h_out), Image.NEAREST)
            sdx = int(fr.get("dx", 0)) * sc
            sdy = (int(fr.get("dy", -16)) + 16) * sc
            bg.paste(rgba, (sdx, sdy), rgba)
            dr = ImageDraw.Draw(bg)
            dr.line([(0, CANVAS_GROUND_Y * sc), (w_out, CANVAS_GROUND_Y * sc)], fill=(52, 211, 153, 180))
            if hb:
                for bx in (hb.get("attack_boxes") or []):
                    cx = CANVAS_CENTER_X + int(fr.get("dx", 0)) + int(bx["cx"])
                    cy = CANVAS_GROUND_Y + (int(fr.get("dy", -16)) + 16) + int(bx["cy"])
                    hw, hh = int(bx["hw"]), int(bx["hh"])
                    dr.rectangle([(cx - hw) * sc, (cy - hh) * sc, (cx + hw) * sc, (cy + hh) * sc], outline=(244, 63, 94, 230), width=2)
                for bx in (hb.get("hurtboxes") or []):
                    cx = CANVAS_CENTER_X + int(fr.get("dx", 0)) + int(bx["cx"])
                    cy = CANVAS_GROUND_Y + (int(fr.get("dy", -16)) + 16) + int(bx["cy"])
                    hw, hh = int(bx["hw"]), int(bx["hh"])
                    dr.rectangle([(cx - hw) * sc, (cy - hh) * sc, (cx + hw) * sc, (cy + hh) * sc], outline=(56, 189, 248, 170), width=1)
            bio_f = io.BytesIO()
            bg.convert("RGB").save(bio_f, format="PNG")
            kf_png_cache[ki] = base64.b64encode(bio_f.getvalue()).decode("ascii")

        expanded: list[dict[str, Any]] = []
        tick_i = 0
        for ki, fr in enumerate(kfs):
            dur = 8 if int(fr.get("dur", 1)) == 255 else max(1, min(60, int(fr.get("dur", 1))))
            for _ in range(dur):
                if startup is not None and active is not None:
                    if tick_i < int(startup):
                        phase = "startup"
                    elif tick_i < int(startup) + int(active):
                        phase = "active"
                    else:
                        phase = "recovery"
                else:
                    phase = "neutral"
                expanded.append({
                    "tick": tick_i,
                    "kf_idx": ki,
                    "phase": phase,
                    "img_b64": kf_png_cache[ki],
                })
                tick_i += 1
                if len(expanded) >= 96:
                    break
            if len(expanded) >= 96:
                break
        return expanded, fd

    cur_kfs = (cur.get("animations") or {}).get(aid) or []
    right_frames, right_fd = _render_side_frames(cur, cur_kfs) if cur_kfs else ([], {})

    left_cfg: dict[str, Any] | None = None
    left_kfs: list[dict[str, Any]] = []
    left_label = ""
    left_rev = ""
    missing_notice = ""

    if mode == "prev_snapshot" or snapshot_id:
        snaps = list_char_snapshots(pid)
        target_sn = None
        if snapshot_id:
            target_sn = next((s for s in snaps if s.get("snapshot_id") == snapshot_id), None)
        else:
            for s in snaps:
                if s.get("revision") and s.get("revision") != cur_rev:
                    target_sn = s
                    break
        if target_sn is not None:
            sid = str(target_sn.get("snapshot_id") or "")
            left_cfg = load_snapshot_config_json(pdir, sid)
            if isinstance(left_cfg, dict):
                left_kfs = (left_cfg.get("animations") or {}).get(aid) or []
                left_label = f"上版快照：{target_sn.get('label') or sid}"
                left_rev = str(target_sn.get("revision") or sid)
        if not left_kfs:
            missing_notice = "尚无不同版本的历史快照，无法与上版做视觉对比（已如实留空，不复制当前版本冒充上版）"
    else:
        if vanilla_bundle is not None:
            left_cfg = vanilla_bundle
            left_kfs = (vanilla_bundle.get("animations") or {}).get(aid) or []
            left_label = f"原版 {cur.get('vanilla_name_zh') or 'ROM'} 基准"
            left_rev = "vanilla_rom"
        else:
            snaps = list_char_snapshots(pid)
            if snaps:
                oldest = snaps[-1]
                sid = str(oldest.get("snapshot_id") or "")
                left_cfg = load_snapshot_config_json(pdir, sid)
                if isinstance(left_cfg, dict):
                    left_kfs = (left_cfg.get("animations") or {}).get(aid) or []
                    left_label = f"初始快照：{oldest.get('label') or sid}"
                    left_rev = str(oldest.get("revision") or sid)
            if not left_kfs:
                missing_notice = "当前作品尚无原版基准或历史对照快照，无法显示左侧对照画面"

    left_frames, left_fd = _render_side_frames(left_cfg, left_kfs) if (left_cfg and left_kfs) else ([], {})
    left_avail = len(left_frames) > 0
    right_avail = len(right_frames) > 0

    return {
        "ok": True,
        "project_id": pid,
        "anim_id": int(aid),
        "mode": mode,
        "source_kind": "editor_preview_not_runtime",
        "source_label": "编辑器逐帧预览（非实机录像）",
        "is_runtime_footage": False,
        "notice": missing_notice or "当前画面由编辑器精灵与关键帧时长合成（非实机录像），可用于核对起手/有效/收招节奏变化。",
        "left_available": left_avail,
        "right_available": right_avail,
        "left_label": left_label or "无对照基准",
        "left_revision": left_rev,
        "left_frame_data": left_fd if left_avail else None,
        "left_total_ticks": len(left_frames),
        "left_recovery_end_tick": len(left_frames) if left_avail else 0,
        "left_frames": left_frames,
        "right_label": f"当前版本 ({cur_rev})",
        "right_revision": cur_rev,
        "right_frame_data": right_fd if right_avail else None,
        "right_total_ticks": len(right_frames),
        "right_recovery_end_tick": len(right_frames) if right_avail else 0,
        "right_frames": right_frames,
    }


def slice_sprite_sheet_and_import(
    pid: str,
    png_bytes: bytes,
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
) -> list[dict[str, Any]]:
    """Slice a grid sprite sheet (from AI generation, Aseprite, or hand-drawn grids) into individual MD frames.

    When `preset="treasure_1994"` (or `lock_scale=True`), computes ONE shared scale factor from the reference
    standing cell (`ref_cell_index`, fallback to median height) and applies it across the whole sheet, preventing
    crouch/attack/jump poses from shrinking or jumping in size!
    """
    cur = load_project_json(pid)
    pal = cur["palettes"]["p1"]
    sheet = Image.open(io.BytesIO(png_bytes)).convert("RGBA")
    sw, sh = sheet.size
    cell_w = sw / max(1, cols)
    cell_h = sh / max(1, rows)

    p_norm = str(preset or "standard").strip().lower()
    use_treasure = p_norm in ("treasure_1994", "treasure", "1994")
    eff_inset = (4 if use_treasure else 0) if edge_inset is None else max(0, int(edge_inset))
    eff_lock = use_treasure if lock_scale is None else bool(lock_scale)

    cells: list[tuple[int, str, Image.Image, str]] = []
    idx_n = 0
    for r in range(rows):
        for c in range(cols):
            if idx_n >= len(names):
                break
            fname = str(names[idx_n] or "").strip()
            cell_mode = str(modes[idx_n]).strip() if (modes and idx_n < len(modes) and modes[idx_n]) else mode
            idx_n += 1
            if not fname:
                continue
            x0 = int(round(c * cell_w)) + eff_inset
            y0 = int(round(r * cell_h)) + eff_inset
            x1 = int(round((c + 1) * cell_w)) - eff_inset
            y1 = int(round((r + 1) * cell_h)) - eff_inset
            if x1 <= x0 + 4 or y1 <= y0 + 4:
                x0, y0 = int(round(c * cell_w)), int(round(r * cell_h))
                x1, y1 = int(round((c + 1) * cell_w)), int(round((r + 1) * cell_h))
            cells.append((idx_n - 1, fname, sheet.crop((x0, y0, x1, y1)), cell_mode))

    sheet_scale = float(fixed_scale) if (fixed_scale is not None and float(fixed_scale) > 0) else None
    if sheet_scale is None and eff_lock and cells:
        measured_h: dict[int, int] = {}
        for cell_idx, _, crop_im, _ in cells:
            bb = measure_keyed_foreground_bbox(crop_im, strip_greenscreen=strip_greenscreen, preset=preset)
            if bb is not None:
                measured_h[cell_idx] = max(1, bb[3] - bb[1] + 1)
        if measured_h:
            ref_h = measured_h.get(int(ref_cell_index))
            if ref_h is None:
                hs = sorted(measured_h.values())
                ref_h = hs[len(hs) // 2]
            sheet_scale = float(target_height) / float(max(1, ref_h))

    imported: list[dict[str, Any]] = []
    for _, fname, crop, cell_mode in cells:
        bio = io.BytesIO()
        crop.save(bio, format="PNG")
        arr, diag = import_png_to_112_canvas(
            bio.getvalue(),
            pal,
            mode=cell_mode,
            target_height=target_height,
            strip_greenscreen=strip_greenscreen,
            auto_fit=auto_fit,
            preset=preset,
            fixed_scale=sheet_scale,
            exclude_hud_slots=exclude_hud_slots,
        )
        save_frame_npy(pid, fname, arr)
        cur.setdefault("frames_meta", {})[fname] = {
            "air": cell_mode == "air",
            "tiles": diag["tiles"],
            "pieces": diag["pieces"],
            "edge_clipped": diag["edge_clipped"],
        }
        imported.append({"name": fname, "diag": diag})

    save_project_json(pid, cur)
    return imported


def export_yyhchar_bytes(pid: str, *, proj_override: dict[str, Any] | None = None) -> bytes:
    """Package a Studio project into a clean, copyright-free `.yyhchar` community ZIP archive.

    STRICT COMPLIANCE GATE FOR VANILLA SKILL MODS (`project_kind == 'vanilla_mod'`):
      - Packs ONLY pure JSON configuration (animations, hitboxes, physics, palettes, modular skills)
        + optional 100% user-created custom FX PNGs (`fx_frames/`) and optional user-uploaded original voices!
      - NEVER exports any vanilla ROM sprite PNGs, vanilla portraits, vanilla kanji, or ROM bytes!
    """
    pdir = project_dir(pid)
    data = proj_override if isinstance(proj_override, dict) else load_project_json(pid)
    pal = data["palettes"]["p1"]
    is_vanilla = data.get("project_kind") == "vanilla_mod"

    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.writestr("character.json", json.dumps(data, ensure_ascii=False, indent=2))
        if not is_vanilla:
            fdir = pdir / "frames"
            if fdir.exists():
                for npy in sorted(fdir.glob("*.npy")):
                    pb = io.BytesIO()
                    indexed_to_rgba(np.load(npy), pal).save(pb, format="PNG")
                    zf.writestr(f"frames/{npy.stem}.png", pb.getvalue())
            if (pdir / "portrait.npy").exists():
                pb = io.BytesIO()
                indexed_to_rgba(np.load(pdir / "portrait.npy"), pal).save(pb, format="PNG")
                zf.writestr("portrait.png", pb.getvalue())
            if (pdir / "kanji.npy").exists():
                pb = io.BytesIO()
                indexed_to_rgba(np.load(pdir / "kanji.npy"), pal).save(pb, format="PNG")
                zf.writestr("kanji.png", pb.getvalue())
        fxdir = pdir / "fx_frames"
        if fxdir.exists():
            for npy in sorted(fxdir.glob("*.npy")):
                if npy.stem in FX_SPEC_BY_KEY:
                    pb = io.BytesIO()
                    indexed_to_rgba(np.load(npy), pal).save(pb, format="PNG")
                    zf.writestr(f"fx_frames/{npy.stem}.png", pb.getvalue())
        vdir = pdir / "voices"
        if vdir.exists():
            for wav in sorted(vdir.glob("*.wav")):
                zf.write(wav, f"voices/{wav.name}")
        if not is_vanilla and (pdir / "voice_bank.bin").exists():
            zf.write(pdir / "voice_bank.bin", "voice_bank.bin")
    return bio.getvalue()


def import_yyhchar_bytes(zip_bytes: bytes, override_id: str | None = None) -> dict[str, Any]:
    """Atomically stage and import a community `.yyhchar` ZIP package (rolls back cleanly on any failure)."""
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        if "character.json" not in zf.namelist():
            raise ValueError("无效的 .yyhchar 文件：缺少 character.json")
        for info in zf.infolist():
            low = info.filename.lower()
            if low.endswith((".gen", ".smd", ".rom")) or (low.endswith(".md") and Path(low).name != "readme.md"):
                raise ValueError(f"合规拦截：Mod 包中严禁包含 ROM 镜像文件 ({info.filename})！")
        data = json.loads(zf.read("character.json").decode("utf-8"))
        is_vanilla = data.get("project_kind") == "vanilla_mod"
        pid = sanitize_project_id(override_id or data.get("id") or data.get("profile", {}).get("name", "imported"))
        pal = snap_palette(data.get("palettes", {}).get("p1", DEFAULT_P1_PALETTE))
        frames_meta = dict(data.get("frames_meta", {}))

        # Stage all extracted assets into a temporary folder first (zero partial corruption on error!)
        with tempfile.TemporaryDirectory(prefix=f"yyh_imp_{pid}_") as td:
            stage = Path(td)
            if not is_vanilla:
                fdir = stage / "frames"
                fdir.mkdir(parents=True, exist_ok=True)
                for member in zf.namelist():
                    if member.startswith("frames/") and member.endswith(".png"):
                        fname = Path(member).stem
                        im = Image.open(io.BytesIO(zf.read(member))).convert("RGBA")
                        arr = rgba_to_indexed_exact_or_nearest(im, pal)
                        if arr.shape != (CANVAS_H, CANVAS_W):
                            canvas = np.zeros((CANVAS_H, CANVAS_W), dtype=np.uint8)
                            h, w = min(CANVAS_H, arr.shape[0]), min(CANVAS_W, arr.shape[1])
                            canvas[:h, :w] = arr[:h, :w]
                            arr = canvas
                        _save_npy_atomic(fdir / f"{fname}.npy", arr)
                        diag = analyze_frame_vdp(arr)
                        frames_meta.setdefault(fname, {})
                        frames_meta[fname].update({
                            "tiles": diag["tiles"],
                            "pieces": diag["pieces"],
                            "edge_clipped": diag["edge_clipped"],
                        })

                if "portrait.png" in zf.namelist():
                    im = Image.open(io.BytesIO(zf.read("portrait.png"))).convert("RGBA").resize((32, 32), Image.NEAREST)
                    _save_npy_atomic(stage / "portrait.npy", rgba_to_indexed_exact_or_nearest(im, pal))
                else:
                    _save_npy_atomic(stage / "portrait.npy", np.ones((32, 32), dtype=np.uint8))

                if "kanji.png" in zf.namelist():
                    im = Image.open(io.BytesIO(zf.read("kanji.png"))).convert("RGBA").resize((32, 16), Image.NEAREST)
                    _save_npy_atomic(stage / "kanji.npy", rgba_to_indexed_exact_or_nearest(im, pal))
                else:
                    _save_npy_atomic(stage / "kanji.npy", render_kanji_nameplate_32x16(data.get("profile", {}).get("kanji", pid)))

            fxdir = stage / "fx_frames"
            for member in zf.namelist():
                if member.startswith("fx_frames/") and member.endswith(".png"):
                    fkey = Path(member).stem
                    if fkey in FX_SPEC_BY_KEY:
                        spec = FX_SPEC_BY_KEY[fkey]
                        im = Image.open(io.BytesIO(zf.read(member))).convert("RGBA").resize((spec["w"], spec["h"]), Image.NEAREST)
                        fxdir.mkdir(parents=True, exist_ok=True)
                        _save_npy_atomic(fxdir / f"{fkey}.npy", rgba_to_indexed_exact_or_nearest(im, pal))

            vdir = stage / "voices"
            extracted_wavs = False
            for member in zf.namelist():
                if member.startswith("voices/") and member.endswith(".wav"):
                    vdir.mkdir(parents=True, exist_ok=True)
                    atomic_write_bytes(vdir / Path(member).name, zf.read(member))
                    extracted_wavs = True

            _ensure_voices_cfg(data)
            if "voice_bank.bin" in zf.namelist():
                atomic_write_bytes(stage / "voice_bank.bin", zf.read("voice_bank.bin"))
                data.setdefault("profile", {})["has_voice_bank"] = True
            elif extracted_wavs:
                compile_project_voice_bank(vdir, data["voices"], stage / "voice_bank.bin")
                data.setdefault("profile", {})["has_voice_bank"] = True

            data["id"] = pid
            data["frames_meta"] = frames_meta

            # Commit staged files cleanly under project lock
            pdir = project_dir(pid)
            with project_write_lock(pdir):
                pdir.mkdir(parents=True, exist_ok=True)
                for sub_name in ("frames", "fx_frames", "voices"):
                    src_sub = stage / sub_name
                    dst_sub = pdir / sub_name
                    if src_sub.is_dir():
                        dst_sub.mkdir(parents=True, exist_ok=True)
                        for f in src_sub.iterdir():
                            if f.is_file():
                                atomic_write_bytes(dst_sub / f.name, f.read_bytes())
                for single in ("portrait.npy", "kanji.npy", "voice_bank.bin"):
                    sf = stage / single
                    if sf.is_file():
                        atomic_write_bytes(pdir / single, sf.read_bytes())
                save_project_json(pid, data)
            return data
