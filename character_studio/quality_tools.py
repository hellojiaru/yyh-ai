# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Pixel-Art Frame Transform, Smart Hitbox Auto-Fit & Quantitative Quality Gate (v1.5).

Eliminates manual toil for both human creators and AI Agents:
  1. `transform_indexed_frame`: crisp nearest-neighbor / outline-aware pixel-art scaling,
     translation, horizontal flip, and exact `(X=56, Y=78)` ground/air alignment.
  2. `normalize_project_frames`: batch scale-consistency & center/ground normalization across
     all frames of a character project while honoring Mega Drive `<= 56t` VDP tile budgets.
  3. `autofit_hitbox_entry` / `autofit_project_hitboxes`: pixel-driven 4-layer collision box
     fitter (Pushbox, Head/Torso/Legs Hurtboxes, Striking-Limb Attack Box, Guard Box) synced
     to exact `(kf.dx, kf.dy + 16)` draw offsets.
  4. `audit_project_quality`: strict 0-100 quantitative quality scorer + actionable defect report
     covering alignment, scale consistency, hitbox-to-sprite coverage, VDP budget, and audio.
"""
from __future__ import annotations

from typing import Any

import numpy as np

from .m68k_parametric import detect_skill_command_conflicts
from .md_vdp import (
    CANVAS_CENTER_X,
    CANVAS_GROUND_Y,
    CANVAS_H,
    CANVAS_W,
    MAX_BANK_TILES,
    MAX_TILES_SAFE,
    analyze_frame_vdp,
)
from .voice_bank import MAX_BANK_BYTES as VOICE_MAX_BANK_BYTES, VOICE_SLOTS


# Animation ID categories (Treasure 1994 Yu Yu Hakusho script semantics)
_ANIM_NEUTRAL_GROUND = {0, 1, 3, 5, 9, 11, 12, 13, 14, 17, 18, 19, 20, 32, 33, 43, 44}
_ANIM_CROUCH = {2, 4, 10, 34, 45, 132, 134}
_ANIM_AIR = {6, 7, 8, 15, 36, 144, 148, 149, 172}
_ANIM_KNOCKDOWN = {40, 41, 42}
_ANIM_ATTACK_GROUND = {128, 129, 130, 131, 160, 161, 162, 164, 165, 166, 167, 170, 184}

_NAME_HINTS_KNOCKDOWN = ("kd_", "knock", "flat", "bounce", "wakeup", "blown", "prone", "lying")
_NAME_HINTS_CROUCH = ("crouch", "cr_", "sweep", "duck", "low_")
_NAME_HINTS_AIR = ("air_", "jump", "leap", "hop", "roll", "tumble", "fly", "fall")
_NAME_HINTS_ATTACK = (
    "jab", "heavy", "kick", "punch", "slash", "rush", "thrust", "backfist",
    "lunge", "sweep", "grab", "throw", "fire", "proj", "wave", "knuckle",
    "tackle", "dunk", "geyser", "upper", "burst", "strike", "atk",
)


def _resample_indexed_crisp(crop: np.ndarray, new_w: int, new_h: int, *, outline_idx: int | None = None) -> np.ndarray:
    """Resize a tight-cropped indexed sprite `(h, w)` to `(new_h, new_w)` preserving crisp pixel art."""
    sh, sw = crop.shape
    new_w = max(1, int(new_w))
    new_h = max(1, int(new_h))
    if new_w == sw and new_h == sh:
        return crop.copy()

    # Upscaling or exact-axis copy: pure nearest-neighbor (zero blur, zero stray colors)
    if new_w >= sw and new_h >= sh:
        ys = np.clip((np.arange(new_h) * sh) // new_h, 0, sh - 1)
        xs = np.clip((np.arange(new_w) * sw) // new_w, 0, sw - 1)
        return crop[np.ix_(ys, xs)].astype(np.uint8)

    # Downscaling: outline-preserving majority mode per target pixel cell
    out = np.zeros((new_h, new_w), dtype=np.uint8)
    for ty in range(new_h):
        y0 = int(ty * sh / new_h)
        y1 = max(y0 + 1, int(np.ceil((ty + 1) * sh / new_h)))
        for tx in range(new_w):
            x0 = int(tx * sw / new_w)
            x1 = max(x0 + 1, int(np.ceil((tx + 1) * sw / new_w)))
            patch = crop[y0:y1, x0:x1]
            nz = patch[patch > 0]
            if nz.size == 0:
                continue
            # Keep foreground pixel if at least ~35% of source cell is opaque
            if nz.size * 3 < patch.size:
                continue
            vals, cnts = np.unique(nz, return_counts=True)
            best = int(vals[int(np.argmax(cnts))])
            if outline_idx is not None and nz.size < patch.size and outline_idx in vals:
                best = outline_idx
            out[ty, tx] = best
    return out


def _detect_dark_outline_idx(arr: np.ndarray) -> int | None:
    """Heuristically identify the outline palette index (usually 1 or 15) on the sprite perimeter."""
    mask = arr > 0
    if not mask.any():
        return None
    # Edge foreground pixels bordering transparent pixels
    padded = np.pad(mask, 1, mode="constant", constant_values=False)
    is_edge = mask & ~(padded[:-2, 1:-1] & padded[2:, 1:-1] & padded[1:-1, :-2] & padded[1:-1, 2:])
    edge_vals = arr[is_edge]
    if edge_vals.size == 0:
        return None
    vals, cnts = np.unique(edge_vals, return_counts=True)
    # Prefer index 1 or 15 if prominent on silhouette boundary
    total = int(edge_vals.size)
    for cand in (1, 15):
        m = np.where(vals == cand)[0]
        if m.size and cnts[m[0]] >= total * 0.22:
            return cand
    return None


def _sprite_core_metrics(arr: np.ndarray) -> dict[str, Any]:
    """Compute tight silhouette bbox AND limb-robust core torso center/bounds."""
    ys, xs = np.where(arr > 0)
    if xs.size == 0:
        return {
            "empty": True,
            "x0": 0, "y0": 0, "x1": 0, "y1": 0,
            "w": 0, "h": 0, "cx": float(CANVAS_CENTER_X), "cy": float(CANVAS_GROUND_Y - 30),
            "foot_y": 0, "core_x0": CANVAS_CENTER_X, "core_x1": CANVAS_CENTER_X,
            "core_cx": float(CANVAS_CENTER_X), "core_w": 0, "pixels": 0,
        }
    x0, x1 = int(xs.min()), int(xs.max())
    y0, y1 = int(ys.min()), int(ys.max())
    w = x1 - x0 + 1
    h = y1 - y0 + 1
    cx = (x0 + x1) / 2.0
    cy = (y0 + y1) / 2.0

    # Core torso horizontal extent: middle 22%..80% vertical band (ignores long arms/kicks/weapons!)
    ty0 = y0 + int(h * 0.22)
    ty1 = y0 + max(1, int(h * 0.80))
    band_mask = arr[ty0 : ty1 + 1, :] > 0
    _, bxs = np.where(band_mask)
    if bxs.size >= 12:
        # 18th..82nd percentile rejects thin extended fists/blades cleanly
        core_x0 = int(round(float(np.percentile(bxs, 18))))
        core_x1 = int(round(float(np.percentile(bxs, 82))))
        core_cx = float(np.median(bxs))
    else:
        core_x0, core_x1, core_cx = x0, x1, cx

    return {
        "empty": False,
        "x0": x0, "y0": y0, "x1": x1, "y1": y1,
        "w": w, "h": h, "cx": round(cx, 1), "cy": round(cy, 1),
        "foot_y": y1,
        "core_x0": core_x0, "core_x1": core_x1,
        "core_cx": round(core_cx, 1),
        "core_w": max(1, core_x1 - core_x0 + 1),
        "pixels": int(xs.size),
    }


def transform_indexed_frame(
    arr: np.ndarray,
    *,
    scale: float = 1.0,
    dx: int = 0,
    dy: int = 0,
    align_mode: str = "none",
    flip_x: bool = False,
    anchor: str = "foot",
    target_height: int | None = None,
    max_tiles: int | None = None,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Transform a 112x112 indexed MD frame with crisp scaling, shifting, flipping, and alignment.

    `align_mode`:
      - `"none"`: preserve anchor position + `(dx, dy)`
      - `"center_ground"`: align core horizontal center to `X=56` and bottom foot to `Y=78` (+ `dx, dy`)
      - `"center_air"`: align silhouette center to `(X=56, Y=46)` (+ `dx, dy`)
      - `"ground_only"`: align bottom foot to `Y=78`, keep X (+ `dx, dy`)
      - `"center_x_only"`: align core horizontal center to `X=56`, keep Y (+ `dx, dy`)
    """
    src = arr.astype(np.uint8)
    m0 = _sprite_core_metrics(src)
    if m0["empty"]:
        return np.zeros((CANVAS_H, CANVAS_W), dtype=np.uint8), {
            **analyze_frame_vdp(src),
            "scale_applied": 1.0,
            "metrics": m0,
        }

    crop = src[m0["y0"] : m0["y1"] + 1, m0["x0"] : m0["x1"] + 1]
    if flip_x:
        crop = crop[:, ::-1].copy()

    outline_idx = _detect_dark_outline_idx(src)
    sh0, sw0 = crop.shape
    eff_scale = float(scale)
    if target_height is not None and target_height > 4:
        eff_scale = float(target_height) / float(max(1, sh0))
    eff_scale = max(0.35, min(2.5, eff_scale))

    # Optionally auto-cap scale so sprite stays within canvas (106px) and VDP tile budget
    max_dim = 104
    if sh0 * eff_scale > max_dim:
        eff_scale = max_dim / float(sh0)
    if sw0 * eff_scale > max_dim:
        eff_scale = min(eff_scale, max_dim / float(sw0))

    cur_scale = eff_scale
    best_canvas: np.ndarray | None = None
    best_diag: dict[str, Any] | None = None

    for _ in range(12):
        nw = max(1, min(CANVAS_W - 4, int(round(sw0 * cur_scale))))
        nh = max(1, min(CANVAS_H - 4, int(round(sh0 * cur_scale))))
        scaled = _resample_indexed_crisp(crop, nw, nh, outline_idx=outline_idx)

        # Compute core center offset inside the scaled crop
        sm = _sprite_core_metrics(scaled)
        crop_core_cx = sm["core_cx"] if not sm["empty"] else nw / 2.0

        if align_mode == "center_ground":
            x_left = int(round(CANVAS_CENTER_X - crop_core_cx)) + int(dx)
            y_top = (CANVAS_GROUND_Y - nh + 1) + int(dy)
        elif align_mode == "center_air":
            x_left = int(round(CANVAS_CENTER_X - nw / 2.0)) + int(dx)
            y_top = int(round(46 - nh / 2.0)) + int(dy)
        elif align_mode == "ground_only":
            x_left = int(round(m0["cx"] - nw / 2.0)) + int(dx)
            y_top = (CANVAS_GROUND_Y - nh + 1) + int(dy)
        elif align_mode == "center_x_only":
            x_left = int(round(CANVAS_CENTER_X - crop_core_cx)) + int(dx)
            y_top = (m0["foot_y"] - nh + 1 if anchor == "foot" else int(round(m0["cy"] - nh / 2.0))) + int(dy)
        else:
            # Preserve original anchor
            if anchor == "center":
                x_left = int(round(m0["cx"] - nw / 2.0)) + int(dx)
                y_top = int(round(m0["cy"] - nh / 2.0)) + int(dy)
            else:
                x_left = int(round(m0["core_cx"] - crop_core_cx)) + int(dx)
                y_top = (m0["foot_y"] - nh + 1) + int(dy)

        # Clamp strictly inside safe margin [2..CANVAS-3] so zero pixels get clipped off
        x_left = max(2, min(CANVAS_W - 2 - nw, x_left))
        y_top = max(2, min(CANVAS_H - 2 - nh, y_top))

        canvas = np.zeros((CANVAS_H, CANVAS_W), dtype=np.uint8)
        canvas[y_top : y_top + nh, x_left : x_left + nw] = scaled
        diag = analyze_frame_vdp(canvas)
        best_canvas = canvas
        best_diag = diag
        if max_tiles is None or diag["tiles"] <= max_tiles or cur_scale <= 0.50:
            break
        cur_scale -= 0.04

    assert best_canvas is not None and best_diag is not None
    m1 = _sprite_core_metrics(best_canvas)
    return best_canvas, {
        **best_diag,
        "scale_applied": round(cur_scale, 3),
        "metrics": m1,
    }


def _classify_frame_roles(data: dict[str, Any]) -> dict[str, str]:
    """Infer semantic pose category per frame name: 'stand' | 'crouch' | 'air' | 'knockdown' | 'attack'."""
    slot_to_frame: dict[str, str] = data.get("slot_to_frame", {})
    hbs: list[dict[str, Any]] = data.get("hitboxes", [])
    anims: dict[str, list[dict[str, Any]]] = data.get("animations", {})
    fmeta: dict[str, dict[str, Any]] = data.get("frames_meta", {})

    frame_anims: dict[str, set[int]] = {}
    frame_has_atk: set[str] = set()
    for aid_s, flist in anims.items():
        if not str(aid_s).isdigit() or not isinstance(flist, list):
            continue
        aid = int(aid_s)
        for fr in flist:
            hbid = int(fr.get("hb_slot", 0))
            if 0 <= hbid < len(hbs):
                hb = hbs[hbid]
                ms = hb.get("meta_slot", hbid)
                fn = slot_to_frame.get(str(ms))
                if fn:
                    frame_anims.setdefault(fn, set()).add(aid)
                    if hb.get("attack_boxes"):
                        frame_has_atk.add(fn)

    all_names = set(slot_to_frame.values()) | set(fmeta.keys())
    roles: dict[str, str] = {}
    for fn in all_names:
        if not fn:
            continue
        low = fn.lower()
        aids = frame_anims.get(fn, set())
        if any(k in low for k in _NAME_HINTS_KNOCKDOWN) or (aids and aids.issubset(_ANIM_KNOCKDOWN)):
            roles[fn] = "knockdown"
        elif any(k in low for k in _NAME_HINTS_CROUCH) or (aids and aids.issubset(_ANIM_CROUCH)):
            roles[fn] = "crouch"
        elif bool(fmeta.get(fn, {}).get("air")) or any(k in low for k in _NAME_HINTS_AIR) or (aids and aids.issubset(_ANIM_AIR)):
            roles[fn] = "air"
        elif fn in frame_has_atk or any(k in low for k in _NAME_HINTS_ATTACK) or bool(aids & _ANIM_ATTACK_GROUND):
            roles[fn] = "attack"
        else:
            roles[fn] = "stand"
    return roles


def _find_reference_stand_metrics(frames_dict: dict[str, np.ndarray], slot_to_frame: dict[str, str]) -> tuple[int, int]:
    """Determine canonical standing `(height, core_width)` from idle frames."""
    hs: list[int] = []
    cws: list[int] = []
    for key in ("1", "2", "3"):
        fn = slot_to_frame.get(key)
        if fn and fn in frames_dict:
            m = _sprite_core_metrics(frames_dict[fn])
            if not m["empty"] and m["h"] >= 28:
                hs.append(m["h"])
                cws.append(m["core_w"])
    if not hs:
        for fn, arr in sorted(frames_dict.items()):
            if "idle" in fn.lower():
                m = _sprite_core_metrics(arr)
                if not m["empty"] and m["h"] >= 28:
                    hs.append(m["h"])
                    cws.append(m["core_w"])
    if hs:
        return int(round(float(np.median(hs)))), max(8, int(round(float(np.median(cws)))))
    all_m = [_sprite_core_metrics(a) for a in frames_dict.values()]
    hs = [m["h"] for m in all_m if not m["empty"] and m["h"] >= 28]
    cws = [m["core_w"] for m in all_m if not m["empty"] and m["h"] >= 28]
    return (int(round(float(np.median(hs)))) if hs else 64), (max(8, int(round(float(np.median(cws))))) if cws else 22)


def _find_reference_stand_height(frames_dict: dict[str, np.ndarray], slot_to_frame: dict[str, str]) -> int:
    return _find_reference_stand_metrics(frames_dict, slot_to_frame)[0]


def normalize_project_frames_dict(
    data: dict[str, Any],
    frames_dict: dict[str, np.ndarray],
    *,
    target_stand_height: int | None = None,
    fix_scale_outliers: bool = True,
    max_tiles_per_frame: int = MAX_TILES_SAFE,
) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    """Batch-normalize alignment (X=56, Y=78) and scale consistency across all project frames in memory."""
    slot_to_frame = data.get("slot_to_frame", {})
    roles = _classify_frame_roles(data)
    ref_h = int(target_stand_height) if (target_stand_height and target_stand_height >= 36) else _find_reference_stand_height(frames_dict, slot_to_frame)
    ref_h = max(44, min(74, ref_h))

    updated: dict[str, np.ndarray] = {}
    changed_list: list[dict[str, Any]] = []
    for fn, arr in sorted(frames_dict.items()):
        m0 = _sprite_core_metrics(arr)
        if m0["empty"]:
            updated[fn] = arr
            continue
        role = roles.get(fn, "stand")
        h0 = m0["h"]

        # Decide scale factor (preserve intended pose height ratios!)
        req_scale = 1.0
        if target_stand_height is not None:
            # Uniformly rescale entire character to target standing height if explicitly requested
            cur_ref = _find_reference_stand_height(frames_dict, slot_to_frame)
            if cur_ref > 0:
                req_scale = ref_h / float(cur_ref)
        if fix_scale_outliers:
            eff_h = h0 * req_scale
            if role == "stand":
                if eff_h < ref_h * 0.80:
                    req_scale = (ref_h * 0.94) / float(h0)
                elif eff_h > ref_h * 1.16:
                    req_scale = (ref_h * 1.06) / float(h0)
            elif role == "attack":
                if eff_h < ref_h * 0.72:
                    req_scale = (ref_h * 0.90) / float(h0)
                elif eff_h > ref_h * 1.18:
                    req_scale = (ref_h * 1.08) / float(h0)
            elif role == "crouch":
                if eff_h < ref_h * 0.50:
                    req_scale = (ref_h * 0.68) / float(h0)
                elif eff_h > ref_h * 0.95:
                    req_scale = (ref_h * 0.76) / float(h0)
            elif role == "air":
                # Allow compact aerial spin/roll (`roll` / `tumble`) to be smaller, scale upright air poses
                is_tuck = any(k in fn.lower() for k in ("roll", "tumble", "spin", "ball"))
                min_ratio = 0.45 if is_tuck else 0.72
                if eff_h < ref_h * min_ratio:
                    req_scale = (ref_h * (0.58 if is_tuck else 0.88)) / float(h0)
                elif eff_h > ref_h * 1.15:
                    req_scale = (ref_h * 1.02) / float(h0)

        align_mode = "center_air" if role == "air" else "center_ground"
        # Grounded forward attacks keep their core torso slightly forward (+2..+4px) so strikes feel snappy
        dx_bias = 0
        if role == "attack":
            # Only bias forward if sprite actually extends more to the right of its core than to the left
            right_reach = m0["x1"] - m0["core_x1"]
            left_reach = m0["core_x0"] - m0["x0"]
            if right_reach > left_reach + 6:
                dx_bias = min(4, int((right_reach - left_reach) // 4))

        new_arr, diag = transform_indexed_frame(
            arr,
            scale=req_scale,
            dx=dx_bias,
            dy=0,
            align_mode=align_mode,
            max_tiles=max_tiles_per_frame,
        )
        updated[fn] = new_arr
        m1 = diag["metrics"]
        if not np.array_equal(arr, new_arr):
            changed_list.append({
                "name": fn,
                "role": role,
                "before": {"h": m0["h"], "cx": m0["cx"], "core_cx": m0["core_cx"], "foot_y": m0["foot_y"]},
                "after": {"h": m1["h"], "cx": m1["cx"], "core_cx": m1["core_cx"], "foot_y": m1["foot_y"]},
                "scale": diag["scale_applied"],
                "tiles": diag["tiles"],
            })

    return updated, {
        "ok": True,
        "ref_stand_height": ref_h,
        "frames_total": len(frames_dict),
        "frames_changed": len(changed_list),
        "changes": changed_list[:40],
    }


# =============================================================================
# Smart Pixel-Driven 4-Layer Hitbox Auto-Fit Engine
# =============================================================================
def _shift_mask(mask: np.ndarray, sdx: int, sdy: int) -> np.ndarray:
    """Shift a `(112, 112)` boolean foreground mask by `(sdx, sdy)` into fighter-local canvas space."""
    if sdx == 0 and sdy == 0:
        return mask
    h, w = mask.shape
    out = np.zeros_like(mask)
    sx0 = max(0, -sdx)
    sx1 = min(w, w - sdx)
    sy0 = max(0, -sdy)
    sy1 = min(h, h - sdy)
    if sx0 < sx1 and sy0 < sy1:
        out[sy0 + sdy : sy1 + sdy, sx0 + sdx : sx1 + sdx] = mask[sy0:sy1, sx0:sx1]
    return out


def _rect_to_box(x0: int, y0: int, x1: int, y1: int) -> dict[str, int]:
    """Convert inclusive pixel rectangle `[x0..x1, y0..y1]` on 112x112 canvas into Treasure `{hw, cx, hh, cy}`."""
    x0 = max(0, min(CANVAS_W - 1, int(x0)))
    x1 = max(x0 + 1, min(CANVAS_W - 1, int(x1)))
    y0 = max(0, min(CANVAS_H - 1, int(y0)))
    y1 = max(y0 + 1, min(CANVAS_H - 1, int(y1)))
    hw = max(3, min(60, int(round((x1 - x0 + 1) / 2.0))))
    hh = max(3, min(60, int(round((y1 - y0 + 1) / 2.0))))
    cx = max(-96, min(96, int(round((x0 + x1) / 2.0)) - CANVAS_CENTER_X))
    cy = max(-110, min(50, int(round((y0 + y1) / 2.0)) - CANVAS_GROUND_Y))
    return {"hw": hw, "cx": cx, "hh": hh, "cy": cy}


def _collect_hb_draw_offsets(data: dict[str, Any]) -> dict[int, tuple[int, int]]:
    """Compute representative `(sdx, sdy)` visual offset `(kf.dx, kf.dy + 16)` for each `hb_slot`."""
    offsets: dict[int, list[tuple[int, int]]] = {}
    for flist in (data.get("animations") or {}).values():
        if not isinstance(flist, list):
            continue
        for fr in flist:
            hbid = int(fr.get("hb_slot", 0))
            sdx = int(fr.get("dx", 0))
            sdy = int(fr.get("dy", -16)) + 16
            offsets.setdefault(hbid, []).append((sdx, sdy))
    out: dict[int, tuple[int, int]] = {}
    for hbid, pts in offsets.items():
        # Prefer the most common offset; median is safe if reused
        dxs = [p[0] for p in pts]
        dys = [p[1] for p in pts]
        out[hbid] = (int(round(float(np.median(dxs)))), int(round(float(np.median(dys)))))
    return out


def autofit_hitbox_entry(
    hb: dict[str, Any],
    arr: np.ndarray,
    *,
    sdx: int = 0,
    sdy: int = 0,
    layers: set[str] | None = None,
) -> dict[str, Any]:
    """Fit Pushbox, Hurtboxes, Attack Box, and Guard Box of one Treasure hitbox entry to real sprite pixels."""
    active_layers = layers if layers is not None else {"push", "hurt", "attack", "guard"}
    rec = {
        "id": int(hb.get("id", 0)),
        "flg": int(hb.get("flg", 0)),
        "meta_slot": int(hb.get("meta_slot", 0)),
        "attack_hdr": dict(hb["attack_hdr"]) if hb.get("attack_hdr") else None,
        "attack_boxes": [dict(b) for b in (hb.get("attack_boxes") or [])],
        "guard_boxes": [dict(b) for b in (hb.get("guard_boxes") or [])],
        "hurtboxes": [dict(b) for b in (hb.get("hurtboxes") or [])],
        "pushbox": dict(hb["pushbox"]) if hb.get("pushbox") else None,
    }
    mask = _shift_mask(arr > 0, sdx, sdy)
    ys, xs = np.where(mask)
    if xs.size < 8:
        return rec

    # Build temporary shifted array to reuse core metrics
    shifted_arr = np.where(mask, 1, 0).astype(np.uint8)
    m = _sprite_core_metrics(shifted_arr)
    x0, y0, x1, y1 = m["x0"], m["y0"], m["x1"], m["y1"]
    sh = m["h"]
    core_x0, core_x1, core_cx, core_w = m["core_x0"], m["core_x1"], m["core_cx"], m["core_w"]

    # 1. Pushbox (Green, 0x08): tight around torso/legs core, grounded at y1
    if "push" in active_layers and rec["pushbox"] is not None:
        p_hw = max(6, min(16, int(round(core_w * 0.44))))
        p_top = y0 + int(round(sh * 0.14))
        p_bot = y1
        if p_bot - p_top < 14:
            p_top = max(0, p_bot - 14)
        p_cx_px = int(round(core_cx))
        rec["pushbox"] = _rect_to_box(p_cx_px - p_hw, p_top, p_cx_px + p_hw, p_bot)

    # 2. Hurtboxes (Blue, 0x10): anatomical bands fitted strictly to real foreground pixels!
    if "hurt" in active_layers and rec["hurtboxes"]:
        n_hurt = len(rec["hurtboxes"])
        if sh < 34 or n_hurt == 1:
            bands = [(0.02, 0.98)]
        elif n_hurt == 2:
            bands = [(0.02, 0.52), (0.48, 0.98)]
        else:
            bands = [(0.00, 0.28), (0.24, 0.65), (0.60, 0.98)]

        new_hurts: list[dict[str, int]] = []
        for f0, f1 in bands:
            by0 = y0 + int(round(sh * f0))
            by1 = max(by0 + 4, y0 + int(round(sh * f1)))
            slice_m = mask[by0 : by1 + 1, :]
            sys_, sxs_ = np.where(slice_m)
            if sxs_.size >= 4:
                # Use 5th..95th percentile horizontally so single stray finger/aura pixel doesn't bloat hurtbox
                bx0 = int(round(float(np.percentile(sxs_, 5))))
                bx1 = int(round(float(np.percentile(sxs_, 95))))
                if bx1 - bx0 < 8:
                    mid = (bx0 + bx1) // 2
                    bx0, bx1 = mid - 4, mid + 4
                ry0 = by0 + int(sys_.min())
                ry1 = by0 + int(sys_.max())
                new_hurts.append(_rect_to_box(bx0, ry0, bx1, ry1))
        if new_hurts:
            rec["hurtboxes"] = new_hurts

    # 3. Attack Boxes (Red, 0x40): detect actual striking extremity (fist/foot/weapon) beyond core torso!
    if "attack" in active_layers and rec["attack_boxes"]:
        # Preserve hit_flag / damage / chip_stun in attack_hdr!
        orig_atk = rec["attack_boxes"][0]
        orig_cy_px = CANVAS_GROUND_Y + int(orig_atk["cy"])
        orig_cx_px = CANVAS_CENTER_X + int(orig_atk["cx"])

        # Measure horizontal protrusion beyond core torso
        fwd_ext = x1 - core_x1
        back_ext = core_x0 - x0

        atk_rect: tuple[int, int, int, int] | None = None
        # Priority 1: If the outermost forward 9px tip is a crisp striking limb (fist / kick / weapon)
        # extending past core center with compact vertical thickness (<= 48% of body height), hug it tightly!
        if x1 >= int(round(core_cx)) + 11:
            tip_x0 = max(x0, x1 - 9)
            tip_sub = mask[:, tip_x0 : x1 + 1]
            tip_ys, _ = np.where(tip_sub)
            if tip_ys.size >= 4:
                ty0 = int(np.percentile(tip_ys, 5))
                ty1 = int(np.percentile(tip_ys, 95))
                if (ty1 - ty0) <= int(sh * 0.48):
                    ay0 = max(0, ty0 - 3)
                    ay1 = min(CANVAS_H - 1, ty1 + 3)
                    if ay1 - ay0 < 12:
                        mid_y = (ay0 + ay1) // 2
                        ay0, ay1 = max(0, mid_y - 6), min(CANVAS_H - 1, mid_y + 6)
                    ax0 = max(0, min(core_x1 - 2, max(int(round(core_cx)) + 1, tip_x0 - 12)))
                    ax1 = min(CANVAS_W - 1, x1 + 3)
                    if ax1 - ax0 < 14:
                        ax0 = max(0, ax1 - 14)
                    atk_rect = (ax0, ay0, ax1, ay1)
        if atk_rect is None and fwd_ext >= 4:
            # Classic forward strike (punch, kick, lunge, sweep, weapon slash):
            # Measure vertical span strictly from the protruding limb TIP beyond core torso (so front leg/foot doesn't bloat a punch box!)
            tip_x0 = max(core_x1 + 2, x1 - max(7, min(14, fwd_ext)))
            tip_sub = mask[:, tip_x0 : x1 + 1]
            tip_ys, _ = np.where(tip_sub)
            if tip_ys.size >= 3:
                ay0 = max(0, int(np.percentile(tip_ys, 5)) - 3)
                ay1 = min(CANVAS_H - 1, int(np.percentile(tip_ys, 95)) + 3)
                ax0 = max(0, min(core_x1 - 2, max(int(round(core_cx)) + 1, tip_x0 - 12)))
                ax1 = min(CANVAS_W - 1, x1 + 3)
                if ay1 - ay0 < 12:
                    mid_y = (ay0 + ay1) // 2
                    ay0, ay1 = max(0, mid_y - 6), min(CANVAS_H - 1, mid_y + 6)
                if ax1 - ax0 < 14:
                    ax0 = max(0, ax1 - 14)
                atk_rect = (ax0, ay0, ax1, ay1)
        if atk_rect is None and orig_cy_px < y0 + int(sh * 0.35):
            # High / Rising Anti-Air (uppercut / jumping upward strike)
            sub_y1 = min(y1, y0 + max(18, int(sh * 0.48)))
            sub = mask[y0 : sub_y1 + 1, :]
            pys, pxs = np.where(sub)
            if pxs.size >= 4:
                ax0 = max(0, int(core_cx) - 2)
                ax1 = min(CANVAS_W - 1, int(pxs.max()) + 4)
                if ax1 - ax0 < 12:
                    ax0 = max(0, ax1 - 12)
                atk_rect = (ax0, max(0, y0 - 2), ax1, sub_y1)
        elif atk_rect is None and orig_cy_px > y0 + int(sh * 0.72):
            # Low sweep / downward air kick
            sub_y0 = max(y0, y1 - max(16, int(sh * 0.38)))
            sub = mask[sub_y0 : y1 + 1, :]
            pys, pxs = np.where(sub)
            if pxs.size >= 4:
                ax0 = max(0, int(core_cx))
                ax1 = min(CANVAS_W - 1, int(pxs.max()) + 4)
                if ax1 - ax0 < 14:
                    ax0 = max(0, ax1 - 14)
                atk_rect = (ax0, sub_y0, ax1, min(CANVAS_H - 1, y1 + 2))
        elif atk_rect is None and back_ext >= 8 and orig_cx_px < CANVAS_CENTER_X:
            # Rearward strike / backfist
            tip_x1 = min(core_x0 - 2, x0 + max(7, min(14, back_ext)))
            sub = mask[:, x0 : max(x0 + 1, tip_x1) + 1]
            pys, _ = np.where(sub)
            if pys.size >= 3:
                ay0 = max(0, int(np.percentile(pys, 5)) - 3)
                ay1 = min(CANVAS_H - 1, int(np.percentile(pys, 95)) + 3)
                atk_rect = (max(0, x0 - 3), ay0, min(CANVAS_W - 1, core_x0 + 4), ay1)

        if atk_rect is None:
            # Check if outermost right 7px column is a compact punch/elbow/kick cluster (e.g. close backfist)
            tip_sub = mask[:, max(x0, x1 - 7) : x1 + 1]
            tip_ys, _ = np.where(tip_sub)
            if tip_ys.size >= 4 and (int(np.percentile(tip_ys, 92)) - int(np.percentile(tip_ys, 8))) < int(sh * 0.48):
                ay0 = max(0, int(np.percentile(tip_ys, 5)) - 3)
                ay1 = min(CANVAS_H - 1, int(np.percentile(tip_ys, 95)) + 3)
                if ay1 - ay0 < 12:
                    mid_y = (ay0 + ay1) // 2
                    ay0, ay1 = max(0, mid_y - 6), min(CANVAS_H - 1, mid_y + 6)
                ax0 = max(0, int(round(core_cx)) - 1)
                ax1 = min(CANVAS_W - 1, x1 + 4)
                atk_rect = (ax0, ay0, ax1, ay1)
            else:
                # Close-range body tackle / rush / spin: cover front half of torso + slight forward reach
                ax0 = max(0, int(round(core_cx)) - 2)
                ax1 = min(CANVAS_W - 1, x1 + 4)
                ay0 = max(0, y0 + int(sh * 0.14))
                ay1 = min(CANVAS_H - 1, y0 + int(sh * 0.78))
                atk_rect = (ax0, ay0, ax1, ay1)

        new_atk = _rect_to_box(*atk_rect)
        rec["attack_boxes"] = [new_atk]

    # 4. Guard / Proximity Box (Amber, 0x20): wrap attack box with +12px forward proximity reach
    if "guard" in active_layers and rec["guard_boxes"]:
        if rec["attack_boxes"]:
            ab = rec["attack_boxes"][0]
            acx = CANVAS_CENTER_X + ab["cx"]
            acy = CANVAS_GROUND_Y + ab["cy"]
            gx0 = max(0, acx - ab["hw"] - 4)
            gx1 = min(CANVAS_W - 1, acx + ab["hw"] + 12)
            gy0 = max(0, acy - ab["hh"] - 4)
            gy1 = min(CANVAS_H - 1, acy + ab["hh"] + 4)
            rec["guard_boxes"] = [_rect_to_box(gx0, gy0, gx1, gy1)]
        else:
            # Startup frame guard proximity box (before active hit frame): forward torso zone
            gx0 = max(0, int(round(core_cx)))
            gx1 = min(CANVAS_W - 1, x1 + 14)
            gy0 = max(0, y0 + int(sh * 0.10))
            gy1 = min(CANVAS_H - 1, y0 + int(sh * 0.85))
            rec["guard_boxes"] = [_rect_to_box(gx0, gy0, gx1, gy1)]

    # Recompute exact Treasure flag byte
    flg = 0
    if rec["attack_boxes"]:
        flg |= 0x40
    if rec["guard_boxes"]:
        flg |= 0x20
    if rec["hurtboxes"]:
        flg |= 0x10
    if rec["pushbox"] is not None:
        flg |= 0x08
    rec["flg"] = flg
    return rec


# Authentic 1994 Official Mega Drive Fighter Standing Height Rulers (measured in pixels on 112x112 canvas)
VANILLA_PHYSIQUE_RULERS: list[dict[str, Any]] = [
    {"id": "yusuke",   "label": "浦饭幽助 (标准少年 63px)", "height": 63, "width": 30, "color": "#38bdf8"},
    {"id": "kuwabara", "label": "桑原和真 (高大青年 71px)", "height": 71, "width": 34, "color": "#fbbf24"},
    {"id": "sensui",   "label": "仙水忍 (修长BOSS 80px)",   "height": 80, "width": 36, "color": "#f43f5e"},
]

# Non-crouch low-pose name hints exempt from the 0.78 standing-height shrinkage alarm
_LOW_POSE_EXEMPT_HINTS = (
    "crouch", "cr_", "sweep", "slide", "roll", "tumble", "spin", "ball",
    "kd", "knockdown", "down", "wakeup", "sit", "kneel", "prone", "low",
)


def scale_all_frames_data(
    data: dict[str, Any],
    frames_dict: dict[str, np.ndarray],
    *,
    scale_factor: float | None = None,
    target_stand_height: int | None = None,
    max_tiles_per_frame: int = MAX_TILES_SAFE,
) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    """Proportionally rescale ALL frames in a project (by explicit `scale_factor` or `target_stand_height`),
    keeping grounded feet locked to Y=78, torso centered on X=56, and enforcing VDP `<= max_tiles_per_frame`."""
    slot_to_frame: dict[str, str] = data.get("slot_to_frame", {})
    roles = _classify_frame_roles(data)
    ref_h, _ = _find_reference_stand_metrics(frames_dict, slot_to_frame)
    if target_stand_height is not None and target_stand_height >= 32:
        eff_factor = float(target_stand_height) / float(max(1, ref_h))
    else:
        eff_factor = float(scale_factor if scale_factor is not None else 1.0)
    eff_factor = max(0.55, min(1.85, eff_factor))

    updated: dict[str, np.ndarray] = {}
    changed: list[dict[str, Any]] = []
    for fn, arr in frames_dict.items():
        role = roles.get(fn, "stand")
        align = "center_air" if role in ("air", "knockdown") else "center_ground"
        new_arr, rep = transform_indexed_frame(
            arr,
            scale=eff_factor,
            align_mode=align,
            max_tiles=max_tiles_per_frame,
        )
        updated[fn] = new_arr
        changed.append({
            "frame": fn,
            "scale_applied": rep["scale_applied"],
            "tiles": rep["tiles"],
            "h": rep["metrics"]["h"] if not rep["metrics"]["empty"] else 0,
        })
    new_ref_h, _ = _find_reference_stand_metrics(updated, slot_to_frame)
    return updated, {
        "ok": True,
        "old_stand_height": ref_h,
        "new_stand_height": new_ref_h,
        "requested_scale": round(eff_factor, 3),
        "frames_scaled": len(updated),
        "sample": changed[:24],
    }


def autofit_project_hitboxes_data(
    data: dict[str, Any],
    frames_dict: dict[str, np.ndarray],
    *,
    hb_ids: list[int] | None = None,
    layers: set[str] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Auto-fit selected or all 181 Treasure hitbox entries in `data['hitboxes']` to actual sprite pixels.

    IMPORTANT 1994 68000 HARDWARE TRUTH (`0x01EB40..0x01EC74`):
      The 68000 engine applies the EXACT SAME `(kf.dx, kf.dy + 16)` draw offset (`$28(a5)` / `$2A(a5)`)
      to BOTH the rendered meta-sprite AND the collision boxes (`d6/d7 + (b1/b3 - 0x80)`).
      Therefore, hitbox coordinates `{cx, cy}` MUST be fitted directly to the unshifted 112x112 sprite
      canvas (`sdx=0, sdy=0`) — NEVER double-shifted by `(kf.dx, kf.dy + 16)`!
    """
    hbs = [dict(h) for h in (data.get("hitboxes") or [])]
    slot_to_frame: dict[str, str] = data.get("slot_to_frame", {})
    target_set = set(int(i) for i in hb_ids) if hb_ids is not None else None

    fitted_count = 0
    attack_fitted = 0
    for idx, hb in enumerate(hbs):
        if target_set is not None and idx not in target_set:
            continue
        ms = hb.get("meta_slot", idx)
        fn = slot_to_frame.get(str(ms))
        if not fn or fn not in frames_dict:
            continue
        new_hb = autofit_hitbox_entry(hb, frames_dict[fn], sdx=0, sdy=0, layers=layers)
        hbs[idx] = new_hb
        fitted_count += 1
        if new_hb.get("attack_boxes"):
            attack_fitted += 1

    return hbs, {
        "ok": True,
        "fitted_entries": fitted_count,
        "attack_entries_fitted": attack_fitted,
        "total_entries": len(hbs),
        "layers": sorted(layers) if layers is not None else ["attack", "guard", "hurt", "push"],
    }


# =============================================================================
# Quantitative Character Quality Audit (0..100 Score + Hard Gate)
# =============================================================================
def audit_project_quality(
    pid: str,
    data: dict[str, Any],
    frames_dict: dict[str, np.ndarray],
    *,
    voice_slots_filled: int = 0,
    voice_bank_bytes: int = 0,
    has_portrait: bool = True,
    has_kanji: bool = True,
) -> dict[str, Any]:
    """Run a strict 5-dimension quantitative quality audit for humans & AI Agents."""
    slot_to_frame: dict[str, str] = data.get("slot_to_frame", {})
    hbs: list[dict[str, Any]] = data.get("hitboxes", [])
    anims: dict[str, list[dict[str, Any]]] = data.get("animations", {})
    roles = _classify_frame_roles(data)
    draw_offsets = _collect_hb_draw_offsets(data)

    used_names = sorted(set(v for v in slot_to_frame.values() if v and v in frames_dict))
    ref_h, ref_cw = _find_reference_stand_metrics(frames_dict, slot_to_frame)

    # 1. VDP Budget (20 pts)
    total_tiles = 0
    max_frame_tiles = 0
    over_safe: list[str] = []
    over_hard: list[str] = []
    clipped: list[str] = []
    for fn in used_names:
        d = analyze_frame_vdp(frames_dict[fn])
        total_tiles += d["tiles"]
        max_frame_tiles = max(max_frame_tiles, d["tiles"])
        if d["over_safe_cap"]:
            over_safe.append(f"{fn}({d['tiles']}t)")
        if d["over_hard_cap"]:
            over_hard.append(f"{fn}({d['tiles']}t)")
        if d["edge_clipped"]:
            clipped.append(fn)

    vdp_score = 20
    if total_tiles > MAX_BANK_TILES:
        vdp_score = 0
    else:
        vdp_score -= min(10, len(over_hard) * 3 + len(over_safe))
        vdp_score -= min(6, len(clipped) * 2)
    vdp_score = max(0, vdp_score)

    # 2. Alignment & Grounding (20 pts) + 3. Scale Consistency (20 pts) + VDP Scanline Width Audit
    off_center_frames: list[dict[str, Any]] = []
    ungrounded_frames: list[dict[str, Any]] = []
    scale_outliers: list[dict[str, Any]] = []
    shrink_outliers: list[dict[str, Any]] = []
    max_frame_width_px = 0
    widest_frame_name = ""

    for fn in used_names:
        m = _sprite_core_metrics(frames_dict[fn])
        if m["empty"]:
            continue
        if m["w"] > max_frame_width_px:
            max_frame_width_px = m["w"]
            widest_frame_name = fn
        role = roles.get(fn, "stand")
        low_fn = fn.lower()
        is_low_exempt = any(k in low_fn for k in _LOW_POSE_EXEMPT_HINTS)
        dx_err = abs(m["core_cx"] - CANVAS_CENTER_X)
        # Allow slightly wider horizontal excursion on active attacks
        dx_lim = 14.0 if role == "attack" else 9.0
        if dx_err > dx_lim:
            off_center_frames.append({"frame": fn, "role": role, "core_cx": m["core_cx"], "delta_x": round(m["core_cx"] - CANVAS_CENTER_X, 1)})
        if role in ("stand", "crouch", "attack"):
            foot_err = abs(m["foot_y"] - CANVAS_GROUND_Y)
            if foot_err > 4:
                ungrounded_frames.append({"frame": fn, "role": role, "foot_y": m["foot_y"], "delta_y": m["foot_y"] - CANVAS_GROUND_Y})

        ratio = m["h"] / float(max(1, ref_h))
        cw_ratio = m["core_w"] / float(max(1, ref_cw))
        if role == "stand" and (ratio < 0.78 or ratio > 1.22):
            item = {"frame": fn, "role": role, "h": m["h"], "ref_h": ref_h, "ratio": round(ratio, 2)}
            scale_outliers.append(item)
            if ratio < 0.78:
                shrink_outliers.append(item)
        elif role == "attack":
            if (not is_low_exempt and ratio < 0.78) or (is_low_exempt and ratio < 0.56) or ratio > 1.28:
                item = {"frame": fn, "role": role, "h": m["h"], "ref_h": ref_h, "ratio": round(ratio, 2)}
                scale_outliers.append(item)
                if not is_low_exempt and ratio < 0.78:
                    shrink_outliers.append(item)
        elif role == "air":
            if (not is_low_exempt and (ratio < 0.68 or cw_ratio < 0.56)) or ratio > 1.32:
                scale_outliers.append({"frame": fn, "role": role, "h": m["h"], "ref_h": ref_h, "core_w": m["core_w"], "ref_cw": ref_cw, "ratio": round(ratio, 2)})

    # Estimate worst-case Mega Drive 320px/scanline sprite pixel budget (2 fighters + 3 FX sub-objects on same Y line)
    fx_specs_w = 32
    est_scanline_px = max_frame_width_px * 2 + fx_specs_w * 3

    n_used = max(1, len(used_names))
    align_score = max(0, int(round(20 * (1.0 - (len(off_center_frames) * 1.2 + len(ungrounded_frames) * 0.8) / n_used))))
    scale_penalty = 0
    if ref_h < 60 or ref_h > 88:
        scale_penalty += 3
    scale_score = max(0, int(round(20 * (1.0 - (len(scale_outliers) * 1.6) / n_used))) - scale_penalty)

    # 4. Hitbox-to-Sprite Fit (25 pts) — checks EVERY animation-referenced hitbox!
    ref_hbs: set[int] = set()
    hb_to_anims: dict[int, list[int]] = {}
    for aid_s, flist in anims.items():
        if not str(aid_s).isdigit() or not isinstance(flist, list):
            continue
        aid = int(aid_s)
        for fr in flist:
            hbid = int(fr.get("hb_slot", 0))
            ref_hbs.add(hbid)
            hb_to_anims.setdefault(hbid, []).append(aid)

    hurt_covs: list[float] = []
    push_dxs: list[float] = []
    bad_hurtboxes: list[dict[str, Any]] = []
    bad_pushboxes: list[dict[str, Any]] = []
    bad_attackboxes: list[dict[str, Any]] = []

    for hbid in sorted(ref_hbs):
        if hbid < 0 or hbid >= len(hbs):
            continue
        hb = hbs[hbid]
        ms = hb.get("meta_slot", hbid)
        fn = slot_to_frame.get(str(ms))
        if not fn or fn not in frames_dict:
            continue
        # Evaluate directly against unshifted 112x112 sprite canvas:
        # 68000 (0x01EB40..0x01EC74) applies +(kf.dx, kf.dy+16) identically to BOTH sprite & hitbox!
        mask = frames_dict[fn] > 0
        npx = int(mask.sum())
        if npx < 12:
            continue
        sm = _sprite_core_metrics(np.where(mask, 1, 0).astype(np.uint8))

        hurts = hb.get("hurtboxes") or []
        if hurts:
            hmask = np.zeros_like(mask)
            for bx in hurts:
                cx = CANVAS_CENTER_X + int(bx["cx"])
                cy = CANVAS_GROUND_Y + int(bx["cy"])
                hw, hh = int(bx["hw"]), int(bx["hh"])
                hmask[max(0, cy - hh) : min(CANVAS_H, cy + hh + 1), max(0, cx - hw) : min(CANVAS_W, cx + hw + 1)] = True
            inter = int((mask & hmask).sum())
            cov = inter / float(npx)
            hurt_covs.append(cov)
            if cov < 0.55:
                bad_hurtboxes.append({
                    "hb_id": hbid,
                    "frame": fn,
                    "anims": sorted(set(hb_to_anims.get(hbid, [])))[:4],
                    "coverage_pct": round(cov * 100.0, 1),
                    "core_cx": sm["core_cx"],
                })

        pb = hb.get("pushbox")
        if pb:
            pcx = CANVAS_CENTER_X + int(pb["cx"])
            pdx = abs(pcx - sm["core_cx"])
            push_dxs.append(pdx)
            if pdx > 10.0:
                bad_pushboxes.append({
                    "hb_id": hbid,
                    "frame": fn,
                    "anims": sorted(set(hb_to_anims.get(hbid, [])))[:4],
                    "push_dx": round(pdx, 1),
                })

        atks = hb.get("attack_boxes") or []
        if atks:
            # Attack box should intersect or sit within <= 10px of sprite pixels (never floating 25px away!)
            amask = np.zeros_like(mask)
            for bx in atks:
                cx = CANVAS_CENTER_X + int(bx["cx"])
                cy = CANVAS_GROUND_Y + int(bx["cy"])
                hw, hh = int(bx["hw"]) + 8, int(bx["hh"]) + 8
                amask[max(0, cy - hh) : min(CANVAS_H, cy + hh + 1), max(0, cx - hw) : min(CANVAS_W, cx + hw + 1)] = True
            if not (mask & amask).any():
                bad_attackboxes.append({
                    "hb_id": hbid,
                    "frame": fn,
                    "anims": sorted(set(hb_to_anims.get(hbid, [])))[:4],
                    "reason": "attack_box_detached_from_sprite",
                })

    avg_hurt_cov = (float(np.mean(hurt_covs)) * 100.0) if hurt_covs else 100.0
    min_hurt_cov = (float(np.min(hurt_covs)) * 100.0) if hurt_covs else 100.0
    avg_push_dx = float(np.mean(push_dxs)) if push_dxs else 0.0
    max_push_dx = float(np.max(push_dxs)) if push_dxs else 0.0

    # Score hitbox fit out of 25
    cov_pts = min(15.0, max(0.0, (avg_hurt_cov - 30.0) / 55.0 * 15.0))
    push_pts = min(6.0, max(0.0, (14.0 - avg_push_dx) / 12.0 * 6.0))
    atk_pts = max(0.0, 4.0 - len(bad_attackboxes) * 1.5)
    hitbox_score = int(round(cov_pts + push_pts + atk_pts))

    # 5. Skills, Voices & HUD Assets (15 pts)
    cmd_conflicts = [c for c in detect_skill_command_conflicts(data.get("skills")) if c.get("severity") == "warning"]
    sv_score = 15
    sv_score -= min(6, len(cmd_conflicts) * 3)
    if voice_slots_filled < 8:
        sv_score -= min(4, (8 - voice_slots_filled) // 2)
    if voice_bank_bytes > VOICE_MAX_BANK_BYTES:
        sv_score -= 6
    if not has_portrait:
        sv_score -= 2
    if not has_kanji:
        sv_score -= 1
    sv_score = max(0, sv_score)

    total_score = int(vdp_score + align_score + scale_score + hitbox_score + sv_score)
    grade = "S" if total_score >= 92 else ("A" if total_score >= 82 else ("B" if total_score >= 70 else ("C" if total_score >= 55 else "D")))

    # Hard blockers vs warnings
    hard_errors: list[str] = []
    advisory_warnings: list[str] = []

    if hurt_covs and avg_hurt_cov < 48.0:
        hard_errors.append(
            f"受击框平均像素覆盖率仅 {avg_hurt_cov:.1f}% (<48%)，存在大面积判定框错位！"
            "请先调用 POST /frames/normalize-batch 对齐精灵，再调用 POST /hitboxes/auto-fit 自动贴合 181 槽判定框。"
        )
    elif bad_hurtboxes:
        sample = ", ".join(f"hb#{b['hb_id']}({b['frame']}:{b['coverage_pct']}%)" for b in bad_hurtboxes[:5])
        advisory_warnings.append(f"有 {len(bad_hurtboxes)} 个受击框像素覆盖率 <55% (平均 {avg_hurt_cov:.1f}%): {sample}")

    if push_dxs and avg_push_dx > 12.0:
        hard_errors.append(
            f"推挤框与人物躯干中轴平均偏差 {avg_push_dx:.1f}px (>12px)！"
            "请调用 POST /frames/normalize-batch 与 POST /hitboxes/auto-fit 自动校准。"
        )
    elif bad_pushboxes:
        sample = ", ".join(f"hb#{b['hb_id']}({b['frame']}:±{b['push_dx']}px)" for b in bad_pushboxes[:5])
        advisory_warnings.append(f"有 {len(bad_pushboxes)} 个推挤框偏移 >10px: {sample}")

    if bad_attackboxes:
        sample = ", ".join(f"hb#{b['hb_id']}({b['frame']})" for b in bad_attackboxes[:5])
        advisory_warnings.append(f"有 {len(bad_attackboxes)} 个攻击框脱离精灵出招肢体: {sample}")

    if len(off_center_frames) >= max(8, int(n_used * 0.35)):
        hard_errors.append(
            f"有 {len(off_center_frames)}/{n_used} 帧严重偏离中轴 X=56（如 {off_center_frames[0]['frame']} 偏移 {off_center_frames[0]['delta_x']:+.1f}px）！"
            "请调用 POST /frames/normalize-batch 批量对齐。"
        )
    elif off_center_frames:
        sample = ", ".join(f"{o['frame']}({o['delta_x']:+.0f}px)" for o in off_center_frames[:6])
        advisory_warnings.append(f"有 {len(off_center_frames)} 帧偏离中轴 X=56: {sample}")

    if ungrounded_frames:
        sample = ", ".join(f"{u['frame']}(y={u['foot_y']})" for u in ungrounded_frames[:6])
        advisory_warnings.append(f"有 {len(ungrounded_frames)} 个地面帧脚底未贴齐 Y=78: {sample}")

    if ref_h < 62:
        advisory_warnings.append(
            f"站姿体型偏矮 ({ref_h}px < 62px，低于 1994 原版浦饭 63px / 桑原 71px / 仙水 80px)！"
            "建议使用 POST /frames/scale-all 或前端「全角色等比缩放」放大并同步重算 181 碰撞框。"
        )
    elif ref_h > 86:
        advisory_warnings.append(
            f"站姿体型偏高 ({ref_h}px > 86px，超过原版仙水 80px)，可能引发画布裁切或 60t VDP 超限。"
        )

    if shrink_outliers:
        sample = ", ".join(f"{s['frame']}(h={s['h']}/{s['ref_h']}px={int(s['ratio']*100)}%)" for s in shrink_outliers[:6])
        advisory_warnings.append(f"放招缩水预警：有 {len(shrink_outliers)} 个非蹲姿/非翻滚帧高度 < 待机 78%: {sample}")
    elif scale_outliers:
        sample = ", ".join(f"{s['frame']}(h={s['h']} vs {s['ref_h']})" for s in scale_outliers[:6])
        advisory_warnings.append(f"有 {len(scale_outliers)} 帧身高比例明显偏离待机基准({ref_h}px): {sample}")

    if est_scanline_px > 320:
        advisory_warnings.append(
            f"MD 硬件扫描线预警：最宽帧 {widest_frame_name}({max_frame_width_px}px) 在双人+3发特效同行时预计占用 {est_scanline_px}px (>320px/line 硬上限)，可能触发水平扫描线精灵裁切！"
        )

    # 6. Honest Craft Checks (v2.1 — closes "false 100/100" blind spots from real Codex/Jinrai audits!)
    # 6a. Treasure 10+2 Body Palette Law: non-aura body frames should NOT paint HUD warm slots [3, 4, 5]
    _aura_hints = ("charge", "aura", "fx", "super", "burst", "flame", "fire", "spark", "glow", "energy")
    hud_leak_frames: list[dict[str, Any]] = []
    for fn in used_names:
        low_fn = fn.lower()
        if any(h in low_fn for h in _aura_hints):
            continue
        arr = frames_dict[fn]
        leak_px = int(np.count_nonzero((arr >= 3) & (arr <= 5)))
        if leak_px > 12:
            hud_leak_frames.append({"frame": fn, "hud_idx345_px": leak_px})

    # 6b. Walk Animation Cadence Benchmark (1994 vanilla: agile 24..34f, poised like Sensui 36..54f; <22f looks frantic!)
    walk_fl = anims.get("5") or []
    walk_cycle_ticks = int(sum(int(fr.get("dur", 0)) for fr in walk_fl)) if isinstance(walk_fl, list) else 0
    walk_unique_poses = len({
        hbs[int(fr.get("hb_slot", 0))].get("meta_slot", int(fr.get("hb_slot", 0)))
        for fr in walk_fl
        if isinstance(fr, dict) and 0 <= int(fr.get("hb_slot", 0)) < len(hbs)
    }) if isinstance(walk_fl, list) else 0

    # 6c. Anti-Template & Untouched Demo Skill Check
    skills_cfg = data.get("skills") or {}
    enabled_skills = [k for k, v in skills_cfg.items() if isinstance(v, dict) and v.get("enabled", True)]
    custom_script_skills = [
        k for k in enabled_skills
        if str((skills_cfg.get(k) or {}).get("behavior", "")) == "custom_script"
    ]
    _demo_skill_names = {"苍锋连斩", "灵光波", "空裂连弹", "天降雷柱", "瞬影双箭", "苍灵融合", "苍岚乱舞"}
    untouched_demo_skills = [
        f"{k}({(skills_cfg.get(k) or {}).get('name', '')})"
        for k in enabled_skills
        if str((skills_cfg.get(k) or {}).get("name", "")).strip() in _demo_skill_names
    ]

    honest_craft_hints: list[str] = []
    is_builtin_demo = (pid == "azure_fang")
    if hud_leak_frames:
        sample = ", ".join(f"{x['frame']}({x['hud_idx345_px']}px)" for x in hud_leak_frames[:5])
        msg = (
            f"10+2 色板合规提醒：{len(hud_leak_frames)} 个常规体表帧使用了 HUD 暖色槽 idx 3..5（{sample}），"
            "双自定义角色同屏或 2P-4P 换色时易串色；导入新图推荐开启 preset='treasure_1994' 自动锁体表色！"
        )
        honest_craft_hints.append(msg)
        if not is_builtin_demo and len(hud_leak_frames) >= max(4, int(n_used * 0.25)):
            advisory_warnings.append(msg)

    if walk_cycle_ticks > 0 and walk_cycle_ticks < 22:
        msg = (
            f"步态节奏提醒：走路动画(#5) 单周期仅 {walk_cycle_ticks} 帧 (<22f)，实机易显得急促脚滑！"
            "参考 1994 原版：灵巧型 24~34f，从容优雅型（仙水）36~52f。"
        )
        honest_craft_hints.append(msg)
        if not is_builtin_demo:
            advisory_warnings.append(msg)

    if not is_builtin_demo and untouched_demo_skills:
        msg = (
            f"模板残留提醒：仍有 {len(untouched_demo_skills)} 个启用技能保留着默认示例「苍锋」名称（{', '.join(untouched_demo_skills[:4])}）。"
            "原版角色无需强凑 7 招，可禁用不需要的槽位或改用 Skill-Forge 王炸预设建立角色辨识度！"
        )
        honest_craft_hints.append(msg)

    if not is_builtin_demo and enabled_skills and len(custom_script_skills) == 0:
        honest_craft_hints.append(
            "机制特色建议：当前全部招式均使用基础模块化原型，建议至少为 1 个招牌小招和终极技挂载 Skill-Forge 68000 机制（如四向遥控自吸收、可踢设置物连锁引爆、原生弹刀当身或双弹绕身）以跳出模板感！"
        )

    return {
        "ok": len(hard_errors) == 0,
        "project_id": pid,
        "score": total_score,
        "grade": grade,
        "recommended_pass_score": 85,
        "scores": {
            "vdp_budget": vdp_score,
            "alignment": align_score,
            "scale_consistency": scale_score,
            "hitbox_fit": hitbox_score,
            "skills_voices": sv_score,
        },
        "metrics": {
            "ref_stand_height": ref_h,
            "used_frames": len(used_names),
            "total_tiles": total_tiles,
            "max_frame_tiles": max_frame_tiles,
            "max_frame_width_px": max_frame_width_px,
            "est_scanline_px": est_scanline_px,
            "avg_hurtbox_coverage_pct": round(avg_hurt_cov, 1),
            "min_hurtbox_coverage_pct": round(min_hurt_cov, 1),
            "avg_pushbox_dx_px": round(avg_push_dx, 1),
            "max_pushbox_dx_px": round(max_push_dx, 1),
            "off_center_count": len(off_center_frames),
            "ungrounded_count": len(ungrounded_frames),
            "scale_outlier_count": len(scale_outliers),
            "shrink_outlier_count": len(shrink_outliers),
            "bad_hurtbox_count": len(bad_hurtboxes),
            "bad_pushbox_count": len(bad_pushboxes),
            "bad_attackbox_count": len(bad_attackboxes),
            "hud_body_leak_count": len(hud_leak_frames),
            "walk_cycle_ticks": walk_cycle_ticks,
            "walk_unique_poses": walk_unique_poses,
            "enabled_skill_count": len(enabled_skills),
            "custom_script_skill_count": len(custom_script_skills),
            "untouched_demo_skill_count": len(untouched_demo_skills),
        },
        "hard_errors": hard_errors,
        "advisory_warnings": advisory_warnings,
        "honest_craft_hints": honest_craft_hints,
        "defects": {
            "off_center_frames": off_center_frames[:20],
            "ungrounded_frames": ungrounded_frames[:20],
            "scale_outliers": scale_outliers[:20],
            "shrink_outliers": shrink_outliers[:20],
            "bad_hurtboxes": sorted(bad_hurtboxes, key=lambda x: x["coverage_pct"])[:20],
            "bad_pushboxes": sorted(bad_pushboxes, key=lambda x: -x["push_dx"])[:20],
            "bad_attackboxes": bad_attackboxes[:20],
            "hud_body_leak_frames": hud_leak_frames[:20],
            "untouched_demo_skills": untouched_demo_skills,
        },
    }
