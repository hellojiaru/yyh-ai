# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Mega Drive VDP 4bpp Packed Tile, 9-bit CRAM Palette & Hardware Guardrail Utilities.

Implements bit-exact Mega Drive VDP encoding/decoding:
- 9-bit CRAM RGB snapping (levels 0, 34, 68, 102, 136, 170, 204, 238)
- HUD-safe palette validation (Index 0 transparent, 1 black outline, 2 pure white, 3..5 red/orange/gold HUD bars)
- 112x112 sprite canvas tile occupancy analysis & Treasure Meta-Sprite 4bpp column-major packing (<= 56t safe cap)
- Smart PNG / green-screen auto-importer (alpha or chroma-key strip, auto foot-baseline align, palette quantization)
- 32x32 HUD Portrait (4x4 column-major) & 32x16 HUD Kanji Nameplate (4x2 column-major) encoders
- Automatic 2P/3P/4P palette swap generator (preserves HUD-safe indices & skin tones)
"""
from __future__ import annotations

import colorsys
import io
import struct
from pathlib import Path
from typing import Any

import numpy as np
try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    Image = ImageDraw = ImageFont = None  # type: ignore[assignment]

# Canonical 112x112 fighter sprite canvas geometry
CANVAS_W = 112
CANVAS_H = 112
CANVAS_CENTER_X = 56
CANVAS_GROUND_Y = 78

# Hardware safety limits (100% 4P-safe within P1's 64-tile VRAM buffer 0x200..0x23F)
MAX_TILES_SAFE = 56
MAX_TILES_HARD = 60
MAX_BANK_TILES = 4096  # 128 KB per-character ROM tile bank

# Mega Drive 3-bit-per-channel DAC levels (matching Genesis Plus GX / hardware)
MD_LEVELS = (0, 34, 68, 102, 136, 170, 204, 238)

# HUD-safe palette slot documentation
PALETTE_SLOT_ROLES = [
    {"index": 0, "role": "透明色 (Transparent)", "hud_locked": True, "hint": "VDP 硬件固定透明"},
    {"index": 1, "role": "纯黑描边 (Outline)", "hud_locked": True, "hint": "角色轮廓与血条黑框"},
    {"index": 2, "role": "纯白高光 (White)", "hud_locked": True, "hint": "HUD 头像白边框与文字"},
    {"index": 3, "role": "HUD 红端 (Red)", "hud_locked": True, "hint": "残血红端 / 角色红色主饰"},
    {"index": 4, "role": "HUD 橙端 (Orange)", "hud_locked": True, "hint": "血条过渡橙 / 角色焰橙"},
    {"index": 5, "role": "HUD 金黄 (Gold)", "hud_locked": True, "hint": "满血黄条 / 角色金饰高光"},
    {"index": 6, "role": "主色深影 (Primary Dark)", "hud_locked": False, "hint": "头发/披风暗部"},
    {"index": 7, "role": "主色亮光 (Primary Light)", "hud_locked": False, "hint": "能量/高光点缀"},
    {"index": 8, "role": "服装暗部 (Outfit Dark)", "hud_locked": False, "hint": "武斗服深阴影"},
    {"index": 9, "role": "服装中调 (Outfit Mid)", "hud_locked": False, "hint": "武斗服主色调"},
    {"index": 10, "role": "服装亮部 (Outfit Light)", "hud_locked": False, "hint": "武斗服亮面"},
    {"index": 11, "role": "能量电弧 (Energy/FX)", "hud_locked": False, "hint": "必杀能量/护具亮色"},
    {"index": 12, "role": "辅助装饰 (Accent)", "hud_locked": False, "hint": "腰带/金属/饰品"},
    {"index": 13, "role": "肤色阴影 (Skin Dark)", "hud_locked": False, "hint": "脸部/手臂暗部"},
    {"index": 14, "role": "肤色中调 (Skin Mid)", "hud_locked": False, "hint": "皮肤主色"},
    {"index": 15, "role": "肤色高光 (Skin Light)", "hud_locked": False, "hint": "皮肤亮面"},
]


def snap_md_channel(v: int) -> int:
    lvl = max(0, min(7, int(round(v / 34.0))))
    return lvl * 34


def snap_md_rgb(rgb: tuple[int, int, int] | list[int]) -> list[int]:
    return [snap_md_channel(int(rgb[0])), snap_md_channel(int(rgb[1])), snap_md_channel(int(rgb[2]))]


def snap_palette(pal: list[list[int]] | list[tuple[int, int, int]]) -> list[list[int]]:
    out = [snap_md_rgb(c) for c in pal[:16]]
    while len(out) < 16:
        out.append([0, 0, 0])
    out[0] = [0, 0, 0]
    out[1] = [0, 0, 0]
    return out


def encode_cram_palette(pal: list[list[int]] | list[tuple[int, int, int]]) -> bytes:
    """Encode 16 RGB triplets into 32-byte Mega Drive CRAM big-endian words (0000 BBB0 GGG0 RRR0)."""
    out = bytearray()
    for i in range(16):
        r, g, b = pal[i] if i < len(pal) else (0, 0, 0)
        rb = max(0, min(7, int(round(r / 34.0))))
        gb = max(0, min(7, int(round(g / 34.0))))
        bb = max(0, min(7, int(round(b / 34.0))))
        word = (bb << 9) | (gb << 5) | (rb << 1)
        out.extend(struct.pack(">H", word))
    return bytes(out)


def decode_cram_palette(data: bytes) -> list[list[int]]:
    out: list[list[int]] = []
    for i in range(16):
        w = struct.unpack_from(">H", data, i * 2)[0]
        r = ((w >> 1) & 7) * 34
        g = ((w >> 5) & 7) * 34
        b = ((w >> 9) & 7) * 34
        out.append([r, g, b])
    return out


def generate_alt_palettes(p1_pal: list[list[int]]) -> dict[str, list[list[int]]]:
    """Generate HUD-safe 2P / 3P / 4P alternate palettes by rotating outfit/accent hues (indices 6..12)
    while locking HUD-safe indices (0..5) and natural skin tones (13..15)."""
    p1 = snap_palette(p1_pal)
    shifts = {"p2": 0.38, "p3": 0.62, "p4": 0.14}
    result = {"p1": p1}
    for key, dh in shifts.items():
        alt = [list(c) for c in p1]
        for idx in range(6, 13):
            r, g, b = [c / 255.0 for c in p1[idx]]
            h, s, v = colorsys.rgb_to_hsv(r, g, b)
            nh = (h + dh) % 1.0
            ns = min(1.0, max(0.25, s * 1.05)) if s > 0.08 else s
            nr, ng, nb = colorsys.hsv_to_rgb(nh, ns, v)
            alt[idx] = snap_md_rgb((int(round(nr * 255)), int(round(ng * 255)), int(round(nb * 255))))
        result[key] = alt
    return result


def indexed_to_rgba(idx_arr: np.ndarray, pal: list[list[int]] | list[tuple[int, int, int]]) -> Image.Image:
    h, w = idx_arr.shape
    lut = np.zeros((16, 4), dtype=np.uint8)
    for i in range(1, min(16, len(pal))):
        lut[i, 0] = pal[i][0]
        lut[i, 1] = pal[i][1]
        lut[i, 2] = pal[i][2]
        lut[i, 3] = 255
    rgba = lut[np.clip(idx_arr, 0, 15)]
    return Image.fromarray(rgba, mode="RGBA")


BODY_SAFE_PALETTE_INDICES: tuple[int, ...] = (1, 2, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15)


def rgba_to_indexed_exact_or_nearest(
    im_rgba: Image.Image,
    pal: list[list[int]] | list[tuple[int, int, int]],
    *,
    strip_greenscreen: bool = False,
    exclude_hud_slots: bool = False,
    allowed_indices: tuple[int, ...] | list[int] | None = None,
) -> np.ndarray:
    """Convert RGBA image to 4-bit indexed array (0=transparent, 1..15=nearest MD palette entry).

    Setting `exclude_hud_slots=True` enforces the 1994 Treasure 10+2 Body Palette Law: body pixels
    quantize strictly into indices `[1, 2, 6..15]`, keeping HUD/FX warm slots `[3..5]` clean for
    intact HP/SP bars and HUD-safe 2P–4P swaps.
    """
    arr = np.array(im_rgba.convert("RGBA"), dtype=np.uint8)
    rgb = arr[:, :, :3].astype(np.int32)
    alpha = arr[:, :, 3] > 127

    if strip_greenscreen:
        # Remove vivid chroma-key green background (#00FF00 / bright green)
        r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
        is_green = (g > 150) & (g - np.maximum(r, b) > 55)
        alpha = alpha & (~is_green)

    out = np.zeros(alpha.shape, dtype=np.uint8)
    if not np.any(alpha):
        return out

    if allowed_indices is not None:
        valid_idxs = [int(i) for i in allowed_indices if 1 <= int(i) < min(16, len(pal))]
    elif exclude_hud_slots:
        valid_idxs = [int(i) for i in BODY_SAFE_PALETTE_INDICES if 1 <= int(i) < min(16, len(pal))]
    else:
        valid_idxs = list(range(1, min(16, len(pal))))
    if not valid_idxs:
        valid_idxs = list(range(1, min(16, len(pal))))

    idx_lut = np.array(valid_idxs, dtype=np.uint8)
    pal_arr = np.array([pal[i] for i in valid_idxs], dtype=np.int32)  # shape (K, 3)
    # Perceptual RGB distance weighting (2*dR^2 + 4*dG^2 + 3*dB^2)
    fg_rgb = rgb[alpha]  # (N, 3)
    diff = fg_rgb[:, None, :] - pal_arr[None, :, :]  # (N, K, 3)
    dist = 2 * diff[:, :, 0] ** 2 + 4 * diff[:, :, 1] ** 2 + 3 * diff[:, :, 2] ** 2
    best_pos = np.argmin(dist, axis=1)
    out[alpha] = idx_lut[best_pos]
    return out


def _despill_and_key_ai_concept(
    arr: np.ndarray,
    *,
    strip_magenta: bool = False,
    despill_2px: bool = False,
) -> np.ndarray:
    """Clean AI concept art RGBA array for 1994 Mega Drive sprites:
    1) Removes chroma-key green (#00FF00), optional magenta (#FF00FF, incl. JPEG noise),
       AND uniform solid corner backdrops via border BFS flood-fill.
    2) Removes semi-transparent anti-aliased fringe and despills green/magenta halo edges
       (2px neighbor replacement when `despill_2px=True`).
    """
    out = arr.copy()
    h, w, _ = out.shape
    r = out[:, :, 0].astype(np.int32)
    g = out[:, :, 1].astype(np.int32)
    b = out[:, :, 2].astype(np.int32)

    # Step 1: Strip vivid green-screen pixels
    is_green = (g > 135) & (g - np.maximum(r, b) > 42)
    out[is_green, 3] = 0

    # Optional magenta chroma-key removal (ideal for AI sprite sheets with #FF00FF flat backdrops)
    if strip_magenta:
        is_mag = (r > 135) & (b > 135) & (r - g > 55) & (b - g > 55)
        soft_mag = (r > 110) & (b > 110) & (r - g > 32) & (b - g > 32) & (np.abs(r - b) < 85)
        mag_bg = is_mag.copy()
        for _ in range(4):
            pad_m = np.pad(mag_bg, 1, mode="constant", constant_values=True)
            adj_m = pad_m[:-2, 1:-1] | pad_m[2:, 1:-1] | pad_m[1:-1, :-2] | pad_m[1:-1, 2:]
            mag_bg = mag_bg | (soft_mag & adj_m)
        out[mag_bg, 3] = 0

    # Step 2: If corners are opaque & mutually consistent (solid white/gray/studio backdrop), flood-fill remove
    corners = [out[0, 0], out[0, w - 1], out[h - 1, 0], out[h - 1, w - 1]]
    opaque_corners = [c[:3].astype(np.int32) for c in corners if int(c[3]) > 200]
    if len(opaque_corners) >= 3:
        med = np.median(np.stack(opaque_corners, axis=0), axis=0)
        corner_spread = max(int(np.abs(c - med).max()) for c in opaque_corners)
        if corner_spread <= 36:
            rgb_i = out[:, :, :3].astype(np.int32)
            diff = np.abs(rgb_i - med[None, None, :]).max(axis=2)
            bg_cand = (out[:, :, 3] > 0) & (diff <= 34)
            # BFS flood-fill strictly from image perimeter so internal body whites/grays stay untouched!
            visited = np.zeros((h, w), dtype=bool)
            q: list[tuple[int, int]] = []
            for x in range(w):
                if bg_cand[0, x]:
                    visited[0, x] = True
                    q.append((0, x))
                if bg_cand[h - 1, x] and not visited[h - 1, x]:
                    visited[h - 1, x] = True
                    q.append((h - 1, x))
            for y in range(1, h - 1):
                if bg_cand[y, 0] and not visited[y, 0]:
                    visited[y, 0] = True
                    q.append((y, 0))
                if bg_cand[y, w - 1] and not visited[y, w - 1]:
                    visited[y, w - 1] = True
                    q.append((y, w - 1))
            head = 0
            while head < len(q):
                cy, cx = q[head]
                head += 1
                for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                    if 0 <= ny < h and 0 <= nx < w and not visited[ny, nx] and bg_cand[ny, nx]:
                        visited[ny, nx] = True
                        q.append((ny, nx))
            out[visited, 3] = 0

    # Step 3: Crisp binary alpha + 1px/2px green & magenta halo edge despill
    out[out[:, :, 3] < 175, 3] = 0
    fg = out[:, :, 3] > 0
    if np.any(fg):
        pad = np.pad(fg, 1, mode="constant", constant_values=False)
        edge1 = fg & (~(pad[:-2, 1:-1] & pad[2:, 1:-1] & pad[1:-1, :-2] & pad[1:-1, 2:]))
        if despill_2px:
            pad_e1 = np.pad(edge1, 1, mode="constant", constant_values=False)
            edge2 = fg & (~edge1) & (pad_e1[:-2, 1:-1] | pad_e1[2:, 1:-1] | pad_e1[1:-1, :-2] | pad_e1[1:-1, 2:])
            rim = edge1 | edge2
        else:
            rim = edge1

        r2 = out[:, :, 0].astype(np.int32)
        g2 = out[:, :, 1].astype(np.int32)
        b2 = out[:, :, 2].astype(np.int32)
        green_halo = rim & (g2 > np.maximum(r2, b2) + 18)
        out[green_halo, 1] = np.maximum(r2[green_halo], b2[green_halo]).astype(np.uint8)

        if strip_magenta or despill_2px:
            mag_spill = rim & (r2 > g2 + 16) & (b2 > g2 + 14) & (b2 > 78)
            if np.any(mag_spill):
                ys, xs = np.where(mag_spill)
                interior = fg & (~rim)
                for y, x in zip(ys, xs):
                    y0, y1 = max(0, y - 2), min(h, y + 3)
                    x0, x1 = max(0, x - 2), min(w, x + 3)
                    patch_m = interior[y0:y1, x0:x1]
                    if np.any(patch_m):
                        med_col = np.median(out[y0:y1, x0:x1, :3][patch_m], axis=0)
                        out[y, x, :3] = med_col.astype(np.uint8)
                    else:
                        out[y, x, 2] = np.uint8(min(int(out[y, x, 2]), int(out[y, x, 1])))
    return out


def _polish_treasure_1994_indexed(
    canvas: np.ndarray,
    pal: list[list[int]],
    *,
    sel_out: bool = True,
    despeckle: bool = True,
    exclude_hud_slots: bool = True,
) -> np.ndarray:
    """Apply authentic 1994 Treasure MD pixel polish:
    1) 1px orphan despeckle inside flat foreground planes (eliminates noisy quantization speckles).
    2) Selective Colored Outlines (sel-out): shades bright perimeter pixels down to their
       material's darker ramp tone instead of leaving glowing white edges or muddy pure-black halos.
    """
    out = canvas.copy()

    if despeckle:
        fg = out > 0
        up = np.pad(out[:-1, :], ((1, 0), (0, 0)), mode="constant")
        dn = np.pad(out[1:, :], ((0, 1), (0, 0)), mode="constant")
        lf = np.pad(out[:, :-1], ((0, 0), (1, 0)), mode="constant")
        rt = np.pad(out[:, 1:], ((0, 0), (0, 1)), mode="constant")
        all_fg_nb = (up > 0) & (dn > 0) & (lf > 0) & (rt > 0) & fg
        diff_all = all_fg_nb & (up != out) & (dn != out) & (lf != out) & (rt != out)
        ys, xs = np.where(diff_all)
        for y, x in zip(ys, xs):
            nbs = [int(up[y, x]), int(dn[y, x]), int(lf[y, x]), int(rt[y, x])]
            best = max(set(nbs), key=nbs.count)
            if nbs.count(best) >= 3:
                out[y, x] = best

    if sel_out:
        valid_body = [i for i in (BODY_SAFE_PALETTE_INDICES if exclude_hud_slots else range(1, 16)) if i < len(pal)]
        lumas = {i: (0.299 * pal[i][0] + 0.587 * pal[i][1] + 0.114 * pal[i][2]) for i in valid_body}
        sel_map: dict[int, int] = {}
        for i in valid_body:
            if lumas[i] < 135.0:
                continue
            ri, gi, bi = pal[i]
            best_dark = None
            best_score = 1e18
            for j in valid_body:
                if j == i or lumas[j] >= lumas[i] - 28.0 or lumas[j] < 18.0:
                    continue
                rj, gj, bj = pal[j]
                scale = max(1.0, lumas[i]) / max(1.0, lumas[j])
                dr = ri - rj * min(2.2, scale)
                dg = gi - gj * min(2.2, scale)
                db = bi - bj * min(2.2, scale)
                hue_err = 2.0 * dr * dr + 4.0 * dg * dg + 3.0 * db * db
                luma_gap = abs((lumas[i] - lumas[j]) - 75.0) * 18.0
                sc = hue_err + luma_gap
                if sc < best_score:
                    best_score = sc
                    best_dark = j
            if best_dark is not None:
                sel_map[i] = best_dark

        if sel_map:
            fg = out > 0
            pad = np.pad(fg, 1, mode="constant", constant_values=False)
            perim = fg & (~(pad[:-2, 1:-1] & pad[2:, 1:-1] & pad[1:-1, :-2] & pad[1:-1, 2:]))
            ys, xs = np.where(perim)
            for y, x in zip(ys, xs):
                v = int(out[y, x])
                if v in sel_map:
                    out[y, x] = sel_map[v]

    return out


def measure_keyed_foreground_bbox(
    im_rgba: Image.Image,
    *,
    strip_greenscreen: bool = False,
    preset: str = "standard",
) -> tuple[int, int, int, int] | None:
    """Return tight `(xmin, ymin, xmax, ymax)` of foreground pixels after applying the requested keying preset."""
    p_norm = str(preset or "standard").strip().lower()
    use_treasure = p_norm in ("treasure_1994", "treasure", "1994")
    use_ai = use_treasure or (p_norm == "ai_concept")
    arr = np.array(im_rgba.convert("RGBA"), dtype=np.uint8)
    if use_ai:
        arr = _despill_and_key_ai_concept(arr, strip_magenta=use_treasure, despill_2px=use_treasure)
    elif strip_greenscreen:
        r, g, b = arr[:, :, 0].astype(np.int32), arr[:, :, 1].astype(np.int32), arr[:, :, 2].astype(np.int32)
        is_green = (g > 150) & (g - np.maximum(r, b) > 55)
        arr[is_green, 3] = 0
    alpha = arr[:, :, 3] > 127
    if not np.any(alpha):
        return None
    ys, xs = np.where(alpha)
    return int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())


def import_png_to_112_canvas(
    png_bytes: bytes,
    pal: list[list[int]],
    *,
    mode: str = "ground",
    target_height: int = 68,
    strip_greenscreen: bool = False,
    auto_fit: bool = True,
    max_tiles: int = MAX_TILES_SAFE,
    preset: str = "standard",
    fixed_scale: float | None = None,
    exclude_hud_slots: bool | None = None,
    sel_out: bool | None = None,
    despeckle: bool | None = None,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Import an arbitrary PNG (pixel art, transparent cutout, green/magenta sheet crop, or AI concept art)
    into a clean, centered, foot-aligned 112x112 MD indexed sprite with strict <= max_tiles VRAM safety.

    Presets:
      - `standard`: crisp nearest/Lanczos import (preserves exact <=112x112 coordinates when auto_fit=False).
      - `ai_concept`: green-screen & solid-backdrop BFS keying + 1px green despill + <=56t auto-fit.
      - `treasure_1994` (RECOMMENDED): full 1994 Treasure quality pipeline — green/magenta/solid keying,
        2px edge despill, strict 10+2 body palette lock (forbids HUD indices 3..5 on character body),
        1px orphan despeckle, selective colored outlines (`sel-out`), and optional `fixed_scale` locking!
    """
    im = Image.open(io.BytesIO(png_bytes)).convert("RGBA")
    p_norm = str(preset or "standard").strip().lower()
    use_treasure = p_norm in ("treasure_1994", "treasure", "1994")
    use_ai_preset = use_treasure or (p_norm == "ai_concept")
    lock_hud_body = use_treasure if exclude_hud_slots is None else bool(exclude_hud_slots)
    do_sel_out = use_treasure if sel_out is None else bool(sel_out)
    do_despeckle = use_treasure if despeckle is None else bool(despeckle)

    # Fast path: already <= 112x112 with auto_fit=False and standard preset (no unexpected recrop/shrink!)
    if not auto_fit and not use_ai_preset and fixed_scale is None and im.width <= CANVAS_W and im.height <= CANVAS_H:
        if im.size == (CANVAS_W, CANVAS_H):
            idx = rgba_to_indexed_exact_or_nearest(
                im, pal, strip_greenscreen=strip_greenscreen, exclude_hud_slots=lock_hud_body,
            )
            diag = analyze_frame_vdp(idx)
            diag["applied_scale"] = 1.0
            diag["hud_slots_locked"] = bool(lock_hud_body)
            return idx, diag
        padded = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
        ox = max(0, (CANVAS_W - im.width) // 2)
        oy = max(0, min(CANVAS_H - im.height, CANVAS_GROUND_Y - im.height)) if mode == "ground" else max(0, (CANVAS_H - im.height) // 2)
        padded.paste(im, (ox, oy))
        idx = rgba_to_indexed_exact_or_nearest(
            padded, pal, strip_greenscreen=strip_greenscreen, exclude_hud_slots=lock_hud_body,
        )
        diag = analyze_frame_vdp(idx)
        diag["applied_scale"] = 1.0
        diag["hud_slots_locked"] = bool(lock_hud_body)
        return idx, diag

    # First strip green/magenta/solid backdrop if requested, then tight-crop foreground
    arr = np.array(im, dtype=np.uint8)
    if use_ai_preset:
        arr = _despill_and_key_ai_concept(arr, strip_magenta=use_treasure, despill_2px=use_treasure)
        im = Image.fromarray(arr, mode="RGBA")
        if fixed_scale is None:
            auto_fit = True
    elif strip_greenscreen:
        r, g, b = arr[:, :, 0].astype(np.int32), arr[:, :, 1].astype(np.int32), arr[:, :, 2].astype(np.int32)
        is_green = (g > 150) & (g - np.maximum(r, b) > 55)
        arr[is_green, 3] = 0
        im = Image.fromarray(arr, mode="RGBA")

    alpha = arr[:, :, 3] > 127
    if not np.any(alpha):
        empty = np.zeros((CANVAS_H, CANVAS_W), dtype=np.uint8)
        diag = analyze_frame_vdp(empty)
        diag["applied_scale"] = 1.0
        return empty, diag

    ys, xs = np.where(alpha)
    crop = im.crop((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))
    cw, ch = crop.size

    # Fit within safe margin inside 112x112 (ground: bottom at y=78, top >= 4; air: centered in y=6..96)
    max_w = 100
    max_h = 76 if mode == "ground" else 88
    if fixed_scale is not None and fixed_scale > 0:
        scale = min(float(fixed_scale), max_w / max(1, cw), max_h / max(1, ch))
    elif auto_fit:
        scale = min(target_height / max(1, ch), max_w / max(1, cw), max_h / max(1, ch))
        if not use_ai_preset and cw <= max_w and ch <= max_h and abs(ch - target_height) <= 10:
            # Already MD pixel-scale: keep 1:1 crisp pixels
            scale = 1.0
    else:
        scale = min(1.0, max_w / max(1, cw), max_h / max(1, ch))

    # Iteratively fit under max_tiles hardware cap if oversized
    best_idx = np.zeros((CANVAS_H, CANVAS_W), dtype=np.uint8)
    final_scale = scale
    for attempt in range(8):
        s = scale * (0.94 ** attempt)
        final_scale = s
        nw = max(4, int(round(cw * s)))
        nh = max(4, int(round(ch * s)))
        resample = Image.NEAREST if abs(s - 1.0) < 1e-4 else Image.LANCZOS
        resized = crop.resize((nw, nh), resample)
        if use_ai_preset:
            rarr = np.array(resized, dtype=np.uint8)
            rarr[rarr[:, :, 3] < (135 if use_treasure else 145), 3] = 0
            resized = Image.fromarray(rarr, mode="RGBA")
        sub_idx = rgba_to_indexed_exact_or_nearest(
            resized, pal, strip_greenscreen=False, exclude_hud_slots=lock_hud_body,
        )

        canvas = np.zeros((CANVAS_H, CANVAS_W), dtype=np.uint8)
        ox = max(4, min(CANVAS_W - 4 - nw, CANVAS_CENTER_X - nw // 2))
        if mode == "ground":
            oy = max(3, min(CANVAS_H - 4 - nh, CANVAS_GROUND_Y - nh))
        else:
            oy = max(4, min(CANVAS_H - 4 - nh, 48 - nh // 2))
        canvas[oy : oy + nh, ox : ox + nw] = sub_idx
        if do_despeckle or do_sel_out:
            canvas = _polish_treasure_1994_indexed(
                canvas, pal, sel_out=do_sel_out, despeckle=do_despeckle, exclude_hud_slots=lock_hud_body,
            )
        best_idx = canvas
        diag = analyze_frame_vdp(canvas)
        if diag["tiles"] <= max_tiles:
            break

    final_diag = analyze_frame_vdp(best_idx)
    final_diag["applied_scale"] = round(float(final_scale), 4)
    final_diag["hud_slots_locked"] = bool(lock_hud_body)
    return best_idx, final_diag


def analyze_frame_vdp(canvas: np.ndarray) -> dict[str, Any]:
    """Run real Mega Drive VDP hardware diagnostics on a 112x112 indexed frame."""
    ys, xs = np.where(canvas > 0)
    if len(ys) == 0:
        return {
            "empty": True,
            "tiles": 0,
            "pieces": 0,
            "bbox": [0, 0, 0, 0],
            "foot_y": 0,
            "edge_clipped": False,
            "over_safe_cap": False,
            "over_hard_cap": False,
            "tile_grid": [],
        }

    xmin, xmax = int(xs.min()), int(xs.max())
    ymin, ymax = int(ys.min()), int(ys.max())
    x0 = (xmin // 8) * 8
    y0 = (ymin // 8) * 8
    x1 = ((xmax // 8) + 1) * 8
    y1 = ((ymax // 8) + 1) * 8

    occ_tiles: list[list[int]] = []
    th_all = (y1 - y0) // 8
    tw_all = (x1 - x0) // 8
    occ = np.zeros((th_all, tw_all), dtype=bool)
    for ty in range(th_all):
        for tx in range(tw_all):
            blk = canvas[y0 + ty * 8 : y0 + (ty + 1) * 8, x0 + tx * 8 : x0 + (tx + 1) * 8]
            cnt = int((blk > 0).sum())
            if cnt > 0:
                occ[ty, tx] = True
                occ_tiles.append([x0 + tx * 8, y0 + ty * 8, cnt])

    # Count hardware sprite pieces using strict 100%-occupied greedy 4x4 packer
    used = np.zeros_like(occ)
    piece_count = 0
    for ty in range(th_all):
        for tx in range(tw_all):
            if not occ[ty, tx] or used[ty, tx]:
                continue
            best = (1, 1)
            best_area = 0
            for ph in range(min(4, th_all - ty), 0, -1):
                for pw in range(min(4, tw_all - tx), 0, -1):
                    if used[ty : ty + ph, tx : tx + pw].any():
                        continue
                    if occ[ty : ty + ph, tx : tx + pw].all():
                        if pw * ph > best_area:
                            best_area = pw * ph
                            best = (pw, ph)
            pw, ph = best
            used[ty : ty + ph, tx : tx + pw] = True
            piece_count += 1

    n_tiles = len(occ_tiles)
    edge_clipped = (ymin <= 1) or (xmin <= 1) or (xmax >= CANVAS_W - 2)
    return {
        "empty": False,
        "tiles": n_tiles,
        "pieces": piece_count,
        "bbox": [xmin, ymin, xmax, ymax],
        "foot_y": ymax,
        "edge_clipped": edge_clipped,
        "over_safe_cap": n_tiles > MAX_TILES_SAFE,
        "over_hard_cap": n_tiles > MAX_TILES_HARD,
        "tile_grid": occ_tiles,
    }


def pack_frame_to_treasure_vdp(
    canvas: np.ndarray,
    start_tile: int,
    *,
    y_offset_rom: int = 2,
    max_tiles_per_frame: int = MAX_TILES_HARD,
) -> tuple[bytes, bytes, int]:
    """Pack a 112x112 indexed frame into Mega Drive 4bpp column-major tiles + Treasure Meta-Sprite descriptor."""
    ys, xs = np.where(canvas > 0)
    if len(ys) == 0:
        # CRITICAL MD HARDWARE RULE: VDP DMA length 0 wraps to 65,536 words (128KB), nuking ALL 64KB VRAM!
        # Always emit a safe 1-tile (32B) blank descriptor with 0 drawn sprite pieces (matching Treasure's own ROM).
        return b"\x00" * 32, struct.pack(">HH", 0x8000 | (start_tile & 0x7FFF), 1) + b"\x80\x00\x00\x00", 1

    x0 = (int(xs.min()) // 8) * 8
    y0 = (int(ys.min()) // 8) * 8
    x1 = ((int(xs.max()) // 8) + 1) * 8
    y1 = ((int(ys.max()) // 8) + 1) * 8
    padded = canvas[y0:y1, x0:x1].copy()
    th_all, tw_all = padded.shape[0] // 8, padded.shape[1] // 8

    counts = np.zeros((th_all, tw_all), dtype=np.int32)
    for ty in range(th_all):
        for tx in range(tw_all):
            counts[ty, tx] = int((padded[ty * 8 : (ty + 1) * 8, tx * 8 : (tx + 1) * 8] > 0).sum())

    occ = counts > 0
    if int(occ.sum()) > max_tiles_per_frame:
        occ_coords = [(int(counts[ty, tx]), ty, tx) for ty in range(th_all) for tx in range(tw_all) if occ[ty, tx]]
        occ_coords.sort()
        for _, ty, tx in occ_coords[: len(occ_coords) - max_tiles_per_frame]:
            occ[ty, tx] = False
            padded[ty * 8 : (ty + 1) * 8, tx * 8 : (tx + 1) * 8] = 0

    used = np.zeros_like(occ)
    pieces: list[tuple[int, int, int, int]] = []
    for ty in range(th_all):
        for tx in range(tw_all):
            if not occ[ty, tx] or used[ty, tx]:
                continue
            best = (1, 1)
            best_area = 0
            for ph in range(min(4, th_all - ty), 0, -1):
                for pw in range(min(4, tw_all - tx), 0, -1):
                    if used[ty : ty + ph, tx : tx + pw].any():
                        continue
                    if occ[ty : ty + ph, tx : tx + pw].all():
                        if pw * ph > best_area:
                            best_area = pw * ph
                            best = (pw, ph)
            pw, ph = best
            used[ty : ty + ph, tx : tx + pw] = True
            pieces.append((tx, ty, pw, ph))

    tile_bytes = bytearray()
    desc_pieces = bytearray()
    rel_tile = 0
    for idx_p, (tx, ty, pw, ph) in enumerate(pieces):
        for cx_t in range(pw):
            for cy_t in range(ph):
                blk = padded[(ty + cy_t) * 8 : (ty + cy_t + 1) * 8, (tx + cx_t) * 8 : (tx + cx_t + 1) * 8]
                for row in range(8):
                    for col in range(0, 8, 2):
                        tile_bytes.append(((int(blk[row, col]) & 0xF) << 4) | (int(blk[row, col + 1]) & 0xF))
        px_center = (x0 + tx * 8 + pw * 4) - CANVAS_CENTER_X
        py_center = y0 + ty * 8 + ph * 4 + y_offset_rom
        is_last = 0x80 if idx_p == len(pieces) - 1 else 0x00
        b0 = is_last | ((px_center + 0x40) & 0x7F)
        b1 = max(0, min(255, py_center))
        b2 = ((pw - 1) << 2) | (ph - 1)
        b3 = rel_tile & 0xFF
        desc_pieces.extend([b0, b1, b2, b3])
        rel_tile += pw * ph

    if rel_tile == 0:
        return b"\x00" * 32, struct.pack(">HH", 0x8000 | (start_tile & 0x7FFF), 1) + b"\x80\x00\x00\x00", 1

    header = struct.pack(">HH", 0x8000 | (start_tile & 0x7FFF), rel_tile)
    return bytes(tile_bytes), header + bytes(desc_pieces), rel_tile


def encode_col_major_4bpp(idx_arr: np.ndarray) -> bytes:
    """Encode an HxW (multiples of 8) indexed image into Mega Drive 4bpp packed column-major tiles."""
    h, w = idx_arr.shape
    assert h % 8 == 0 and w % 8 == 0
    tw, th = w // 8, h // 8
    out = bytearray()
    for tx in range(tw):
        for ty in range(th):
            blk = idx_arr[ty * 8 : (ty + 1) * 8, tx * 8 : (tx + 1) * 8]
            for row in range(8):
                for col in range(0, 8, 2):
                    out.append(((int(blk[row, col]) & 0xF) << 4) | (int(blk[row, col + 1]) & 0xF))
    return bytes(out)


def decode_col_major_4bpp(data: bytes, tw: int, th: int) -> np.ndarray:
    """Decode Mega Drive 4bpp packed column-major tiles back into an (th*8, tw*8) indexed array."""
    out = np.zeros((th * 8, tw * 8), dtype=np.uint8)
    pos = 0
    for tx in range(tw):
        for ty in range(th):
            for row in range(8):
                for col in range(0, 8, 2):
                    b = data[pos]
                    pos += 1
                    out[ty * 8 + row, tx * 8 + col] = (b >> 4) & 0xF
                    out[ty * 8 + row, tx * 8 + col + 1] = b & 0xF
    return out


def render_kanji_nameplate_32x16(text: str) -> np.ndarray:
    """Render a crisp 32x16 Mega Drive HUD character nameplate (idx 0=transparent, 1=shadow, 2=white)."""
    text = (text or "新角").strip()[:4]
    mask = Image.new("L", (32, 16), 0)
    draw = ImageDraw.Draw(mask)
    font = None
    font_candidates = [
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        r"C:\Windows\Fonts\msgothic.ttc",
        r"C:\Windows\Fonts\msyh.ttc",
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    ]
    size = 13 if len(text) <= 2 else (10 if len(text) == 3 else 8)
    for fp in font_candidates:
        if Path(fp).exists():
            try:
                font = ImageFont.truetype(fp, size)
                break
            except Exception:
                pass
    if font is None:
        font = ImageFont.load_default()
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    ox = max(0, (31 - tw) // 2 - bbox[0])
    oy = max(0, (15 - th) // 2 - bbox[1])
    draw.text((ox, oy), text, fill=255, font=font)
    arr = np.array(mask) > 110
    out = np.zeros((16, 32), dtype=np.uint8)
    # 1px (+1,+1) drop shadow in idx 1, foreground in idx 2 (exact Treasure HUD spec)
    out[1:, 1:][arr[:-1, :-1]] = 1
    out[arr] = 2
    return out


def encode_portrait_png_to_32x32(
    png_bytes: bytes,
    pal: list[list[int]],
    *,
    exclude_hud_slots: bool = True,
    add_treasure_border: bool = False,
) -> tuple[np.ndarray, bytes]:
    """Quantize an uploaded portrait image into a crisp 32x32 4bpp column-major MD HUD portrait (512B).

    When `add_treasure_border=True`, frames the portrait with the authentic 1994 Treasure double border
    (1px black `idx=1` outer + 1px white `idx=2` inner) while keeping portrait pixels HUD-safe (`[1,2,6..15]`).
    """
    im = Image.open(io.BytesIO(png_bytes)).convert("RGBA")
    if add_treasure_border:
        inner = im.resize((28, 28), Image.LANCZOS)
        inner_idx = rgba_to_indexed_exact_or_nearest(
            inner, pal, strip_greenscreen=False, exclude_hud_slots=exclude_hud_slots,
        )
        inner_idx[inner_idx == 0] = 1
        idx = np.ones((32, 32), dtype=np.uint8)
        idx[1:31, 1:31] = 2
        idx[2:30, 2:30] = inner_idx
    else:
        im32 = im.resize((32, 32), Image.LANCZOS)
        idx = rgba_to_indexed_exact_or_nearest(
            im32, pal, strip_greenscreen=False, exclude_hud_slots=exclude_hud_slots,
        )
        idx[idx == 0] = 1
    return idx, encode_col_major_4bpp(idx)
