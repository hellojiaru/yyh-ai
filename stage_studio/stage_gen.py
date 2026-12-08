# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
"""Procedural 2048x1024 Seamless Dual-Plane HD-2D Stage Art Generator, Image Processing & Blueprints.

Exact Mega Drive VDP -> 2048x1024 Texture Coordinate Mapping (verified from stages_vdp_spec.json):
  - Width  = 2048 px (512 MD px x 4, wraps horizontally via GL_REPEAT!)
  - Height = 1024 px (256 MD px x 4, VScroll ~ 40 MD px = 160 HD px)
  - y =   0..224 : Upper sky / HUD header zone (safe background)
  - y = 224..640 : Mid panorama (Plane B sky/peaks/moon/skyline + Plane A upper arches/pillars)
  - y = 640..760 : Horizon & back-lane battle floor (nt_y ~ 160..190)
  - y = 760..960 : Front-lane battle floor (nt_y ~ 190..240)
  - y = 960..1024: Near foreground apron / trim
"""
from __future__ import annotations

import io
import math
import struct
import wave
from collections import deque
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

STAGE_W = 2048
STAGE_H = 1024


def _periodic_wave(x_rad: np.ndarray, harmonics: list[tuple[int, float, float]]) -> np.ndarray:
    """Strictly 2*pi-periodic 1D wave so left (x=0) and right (x=2048) join with 0.0px seam!"""
    out = np.zeros_like(x_rad, dtype=np.float32)
    for freq, amp, phase in harmonics:
        out += amp * np.sin(freq * x_rad + phase)
    return out


def _make_sky_gradient(h: int, w: int, stops: list[tuple[float, tuple[int, int, int]]]) -> np.ndarray:
    y = np.linspace(0.0, 1.0, h, dtype=np.float32)
    col = np.zeros((h, 3), dtype=np.float32)
    for i in range(len(stops) - 1):
        t0, c0 = stops[i]
        t1, c1 = stops[i + 1]
        m = (y >= t0) & (y <= t1)
        if not np.any(m):
            continue
        f = (y[m] - t0) / max(1e-6, (t1 - t0))
        for ch in range(3):
            col[m, ch] = c0[ch] * (1.0 - f) + c1[ch] * f
    return np.broadcast_to(col[:, None, :], (h, w, 3)).astype(np.uint8).copy()


def _draw_stars(img: Image.Image, count: int, seed: int, y_max: int = 580, tint: tuple[int, int, int] = (235, 244, 255)) -> None:
    rng = np.random.default_rng(seed)
    draw = ImageDraw.Draw(img)
    xs = rng.integers(0, STAGE_W, size=count)
    ys = rng.integers(24, y_max, size=count)
    rs = rng.choice([1, 1, 2, 2, 3], size=count)
    bs = rng.uniform(0.45, 1.0, size=count)
    for x, y, r, b in zip(xs, ys, rs, bs):
        c = tuple(int(min(255, v * b)) for v in tint)
        draw.ellipse((int(x - r), int(y - r), int(x + r), int(y + r)), fill=c)


def _draw_cel_clouds(
    img: Image.Image,
    y_center: int,
    amp: float,
    color_top: tuple[int, int, int, int],
    color_bot: tuple[int, int, int, int],
    seed: int,
    count: int = 16,
) -> None:
    ov = Image.new("RGBA", (STAGE_W, STAGE_H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    rng = np.random.default_rng(seed)
    for i in range(count):
        cx = int((i + rng.uniform(-0.25, 0.25)) * (STAGE_W / count)) % STAGE_W
        cy = int(y_center + rng.uniform(-amp, amp))
        rw = int(rng.uniform(120, 270))
        rh = int(rng.uniform(28, 62))
        for dx in (-STAGE_W, 0, STAGE_W):
            d.ellipse((cx + dx - rw, cy - rh, cx + dx + rw, cy + rh), fill=color_bot)
            d.ellipse((cx + dx - int(rw * 0.85), cy - int(rh * 1.05), cx + dx + int(rw * 0.78), cy + int(rh * 0.45)), fill=color_top)
    ov = ov.filter(ImageFilter.GaussianBlur(radius=3))
    img.alpha_composite(ov)


def _draw_perspective_floor(
    pa: Image.Image,
    y_top: int,
    y_bot: int,
    c_far: tuple[int, int, int],
    c_near: tuple[int, int, int],
    line_col: tuple[int, int, int, int],
    n_cols: int = 16,
    n_rows: int = 8,
    glow_under: tuple[int, int, int, int] | None = None,
) -> None:
    arr = np.array(pa, dtype=np.uint8)
    h_span = max(1, y_bot - y_top)
    ys = np.arange(y_top, y_bot, dtype=np.float32)
    t = ((ys - y_top) / float(h_span))[:, None]
    for ch in range(3):
        vals = np.clip(c_far[ch] * (1.0 - t) + c_near[ch] * t, 0, 255).astype(np.uint8)
        arr[y_top:y_bot, :, ch] = vals
    arr[y_top:y_bot, :, 3] = 255
    pa.paste(Image.fromarray(arr, mode="RGBA"))

    d = ImageDraw.Draw(pa, "RGBA")
    if glow_under is not None:
        # Glowing crack/magma/neon seams under floor tiles
        for r in range(1, n_rows):
            rt = (r / float(n_rows)) ** 1.35
            yy = int(y_top + rt * h_span)
            d.line((0, yy, STAGE_W, yy), fill=glow_under, width=max(2, int(2 + rt * 5)))
    # Crisp horizontal tile rows (cel-anime perspective spacing)
    for r in range(n_rows + 1):
        rt = (r / float(n_rows)) ** 1.35
        yy = int(y_top + rt * h_span)
        d.line((0, yy, STAGE_W, yy), fill=line_col, width=max(2, int(2 + rt * 3)))
    # Vertical tile seams (strictly periodic across 2048px!)
    step = STAGE_W / float(n_cols)
    for c in range(n_cols):
        x0 = int(round(c * step))
        d.line((x0, y_top, x0, y_bot), fill=line_col, width=3)
    # Crisp horizon lip highlight + cel ink outline
    d.rectangle((0, y_top - 8, STAGE_W, y_top + 4), fill=(min(255, c_far[0] + 45), min(255, c_far[1] + 40), min(255, c_far[2] + 45), 255))
    d.line((0, y_top - 8, STAGE_W, y_top - 8), fill=(12, 10, 18, 255), width=4)
    d.line((0, y_top + 4, STAGE_W, y_top + 4), fill=(12, 10, 18, 220), width=3)


def generate_procedural_stage(theme_id: str) -> tuple[Image.Image, Image.Image, Image.Image]:
    """Generate 100% original, copyright-free 2048x1024 seamless (plane_b RGB, plane_a RGBA, thumb RGB)."""
    x_rad = np.linspace(0.0, 2.0 * math.pi, STAGE_W, endpoint=False, dtype=np.float32)

    if theme_id == "cyber_rooftop":
        # Plane B: Deep neon midnight sky + holographic moon + layered glowing skyscrapers
        pb_arr = _make_sky_gradient(STAGE_H, STAGE_W, [
            (0.00, (10, 12, 34)),
            (0.32, (24, 18, 66)),
            (0.62, (62, 22, 92)),
            (0.82, (20, 48, 96)),
            (1.00, (8, 12, 26)),
        ])
        pb = Image.fromarray(pb_arr, mode="RGB").convert("RGBA")
        _draw_stars(pb, 220, seed=2099, y_max=480, tint=(180, 238, 255))
        d_b = ImageDraw.Draw(pb, "RGBA")
        # Giant synthwave hologram sun/moon
        mx, my, mr = 1024, 380, 145
        for k in range(5, 0, -1):
            d_b.ellipse((mx - mr - k * 24, my - mr - k * 24, mx + mr + k * 24, my + mr + k * 24), fill=(255, 45, 165, 18))
        d_b.ellipse((mx - mr, my - mr, mx + mr, my + mr), fill=(255, 92, 178, 235))
        for sy in range(my - 20, my + mr, 18):
            d_b.rectangle((mx - mr, sy, mx + mr, sy + 6), fill=(36, 18, 72, 220))
        # Distant skyline silhouettes (periodic)
        rng = np.random.default_rng(2099)
        for layer, (col, wmin, wmax, hmin, hmax, win_col) in enumerate([
            ((16, 20, 52, 255), 55, 120, 200, 420, (56, 218, 255, 185)),
            ((12, 14, 38, 255), 75, 150, 140, 320, (245, 72, 188, 210)),
        ]):
            bx = 0
            while bx < STAGE_W:
                bw = int(rng.integers(wmin, wmax))
                if bx + bw > STAGE_W:
                    bw = STAGE_W - bx
                bh = int(rng.integers(hmin, hmax))
                by = 760 - bh
                d_b.rectangle((bx, by, bx + bw - 4, 780), fill=col, outline=(6, 8, 20, 255), width=2)
                # Neon rooftop trim
                d_b.line((bx, by, bx + bw - 4, by), fill=win_col, width=3)
                # Glowing window grid
                for wy in range(by + 16, 730, 22):
                    for wx in range(bx + 10, bx + bw - 14, 18):
                        if rng.random() > 0.38:
                            d_b.rectangle((wx, wy, wx + 9, wy + 11), fill=win_col)
                bx += bw
        plane_b = pb.convert("RGB")

        # Plane A: High-tech rooftop battle deck + neon safety rails + glowing hologram towers
        plane_a = Image.new("RGBA", (STAGE_W, STAGE_H), (0, 0, 0, 0))
        _draw_perspective_floor(
            plane_a, 684, 1024,
            c_far=(30, 38, 62), c_near=(18, 24, 42),
            line_col=(48, 215, 255, 130), n_cols=16, n_rows=8,
            glow_under=(232, 68, 210, 75),
        )
        d_a = ImageDraw.Draw(plane_a, "RGBA")
        # Neon caution rail along back edge (y=624..684)
        for rx in range(0, STAGE_W, 128):
            d_a.rectangle((rx + 8, 616, rx + 22, 684), fill=(26, 34, 56, 255), outline=(8, 12, 22, 255), width=2)
            d_a.rectangle((rx + 22, 632, rx + 128, 640), fill=(34, 211, 238, 220))
            d_a.rectangle((rx + 22, 654, rx + 128, 660), fill=(244, 63, 168, 190))
        # Periodic neon cyber beacons
        for px in (256, 768, 1280, 1792):
            d_a.rectangle((px - 22, 460, px + 22, 684), fill=(22, 28, 48, 255), outline=(8, 10, 18, 255), width=3)
            d_a.rectangle((px - 10, 476, px + 10, 660), fill=(34, 211, 238, 215))
            d_a.rectangle((px - 44, 412, px + 44, 462), fill=(20, 14, 44, 230), outline=(244, 63, 168, 255), width=3)

    elif theme_id == "moonlit_shrine":
        pb_arr = _make_sky_gradient(STAGE_H, STAGE_W, [
            (0.00, (8, 14, 34)),
            (0.35, (18, 30, 68)),
            (0.65, (38, 52, 98)),
            (0.84, (58, 64, 108)),
            (1.00, (16, 22, 42)),
        ])
        pb = Image.fromarray(pb_arr, mode="RGB").convert("RGBA")
        _draw_stars(pb, 260, seed=1994, y_max=540, tint=(245, 248, 255))
        d_b = ImageDraw.Draw(pb, "RGBA")
        # Luminous full moon
        mx, my, mr = 1024, 340, 132
        for k in range(6, 0, -1):
            d_b.ellipse((mx - mr - k * 26, my - mr - k * 26, mx + mr + k * 26, my + mr + k * 26), fill=(235, 240, 255, 16))
        d_b.ellipse((mx - mr, my - mr, mx + mr, my + mr), fill=(252, 246, 224, 255))
        _draw_cel_clouds(pb, 440, 55, (120, 140, 195, 78), (48, 62, 112, 85), seed=402, count=14)
        # Misty periodic mountain ridges
        for y_base, amp, col in [
            (610, 95.0, (24, 34, 66, 255)),
            (670, 65.0, (16, 26, 48, 255)),
        ]:
            ridge = y_base - amp * np.abs(_periodic_wave(x_rad, [(2, 0.55, 0.4), (5, 0.30, 1.2), (9, 0.15, 2.1)]))
            pts = [(int(x), int(ridge[x])) for x in range(0, STAGE_W, 8)] + [(STAGE_W, STAGE_H), (0, STAGE_H)]
            d_b.polygon(pts, fill=col)
        # Bamboo silhouettes in mid-background
        rng = np.random.default_rng(771)
        for bx in range(18, STAGE_W, 38):
            bw = int(rng.integers(5, 11))
            tilt = int(rng.integers(-18, 19))
            d_b.line((bx, 740, bx + tilt, 250 + int(rng.integers(0, 180))), fill=(14, 30, 34, 210), width=bw)
        plane_b = pb.convert("RGB")

        # Plane A: Stone shrine courtyard + vermilion Torii gates + warm glowing stone lanterns
        plane_a = Image.new("RGBA", (STAGE_W, STAGE_H), (0, 0, 0, 0))
        _draw_perspective_floor(
            plane_a, 688, 1024,
            c_far=(64, 68, 86), c_near=(44, 48, 66),
            line_col=(24, 26, 38, 210), n_cols=16, n_rows=8,
        )
        d_a = ImageDraw.Draw(plane_a, "RGBA")
        # Vermilion Torii Archways (periodic every 1024px)
        for tx in (512, 1536):
            # Pillars
            d_a.rectangle((tx - 155, 360, tx - 122, 692), fill=(186, 38, 34, 255), outline=(18, 10, 14, 255), width=3)
            d_a.rectangle((tx + 122, 360, tx + 155, 692), fill=(186, 38, 34, 255), outline=(18, 10, 14, 255), width=3)
            # Lower crossbeam (Nuki)
            d_a.rectangle((tx - 205, 412, tx + 205, 438), fill=(176, 34, 30, 255), outline=(18, 10, 14, 255), width=3)
            # Upper curved lintel (Kasagi)
            d_a.polygon([(tx - 242, 348), (tx + 242, 348), (tx + 220, 382), (tx - 220, 382)], fill=(205, 44, 38, 255), outline=(18, 10, 14, 255))
            d_a.polygon([(tx - 246, 336), (tx + 246, 336), (tx + 242, 354), (tx - 242, 354)], fill=(24, 26, 36, 255))
            # Center plaque
            d_a.rectangle((tx - 24, 378, tx + 24, 434), fill=(28, 26, 34, 255), outline=(232, 188, 72, 255), width=3)
        # Warm stone lanterns
        for lx in (192, 832, 1216, 1856):
            d_a.ellipse((lx - 48, 534, lx + 48, 630), fill=(255, 198, 92, 48))
            d_a.rectangle((lx - 14, 608, lx + 14, 690), fill=(96, 100, 118, 255), outline=(18, 20, 30, 255), width=2)
            d_a.rectangle((lx - 20, 566, lx + 20, 610), fill=(255, 224, 132, 245), outline=(32, 34, 46, 255), width=3)
            d_a.polygon([(lx - 34, 568), (lx + 34, 568), (lx, 540)], fill=(78, 84, 102, 255), outline=(18, 20, 30, 255))

    elif theme_id == "glacial_citadel":
        pb_arr = _make_sky_gradient(STAGE_H, STAGE_W, [
            (0.00, (6, 16, 36)),
            (0.32, (12, 36, 68)),
            (0.62, (24, 72, 112)),
            (0.84, (58, 122, 168)),
            (1.00, (20, 44, 76)),
        ])
        pb = Image.fromarray(pb_arr, mode="RGB").convert("RGBA")
        _draw_stars(pb, 200, seed=909, y_max=520, tint=(210, 246, 255))
        # Aurora borealis ribbons (strictly periodic!)
        aur = Image.new("RGBA", (STAGE_W, STAGE_H), (0, 0, 0, 0))
        da = ImageDraw.Draw(aur, "RGBA")
        for band, (y0, col) in enumerate([
            (250, (42, 245, 185, 62)),
            (310, (56, 198, 255, 58)),
            (370, (165, 108, 255, 48)),
        ]):
            wave_y = y0 + 55.0 * _periodic_wave(x_rad, [(2, 0.7, band * 1.1), (4, 0.3, band * 2.0)])
            for x in range(0, STAGE_W, 8):
                yy = int(wave_y[x])
                da.line((x, yy - 64, x, yy + 64), fill=col, width=8)
        aur = aur.filter(ImageFilter.GaussianBlur(radius=14))
        pb.alpha_composite(aur)
        d_b = ImageDraw.Draw(pb, "RGBA")
        for y_base, amp, col in [
            (630, 145.0, (42, 92, 142, 255)),
            (690, 95.0,  (28, 66, 112, 255)),
        ]:
            ridge = y_base - amp * np.abs(_periodic_wave(x_rad, [(3, 0.52, 0.2), (7, 0.32, 1.5), (11, 0.16, 0.7)]))
            pts = [(int(x), int(ridge[x])) for x in range(0, STAGE_W, 8)] + [(STAGE_W, STAGE_H), (0, STAGE_H)]
            d_b.polygon(pts, fill=col, outline=(165, 232, 255, 140))
        plane_b = pb.convert("RGB")

        plane_a = Image.new("RGBA", (STAGE_W, STAGE_H), (0, 0, 0, 0))
        _draw_perspective_floor(
            plane_a, 686, 1024,
            c_far=(118, 186, 224), c_near=(74, 138, 186),
            line_col=(218, 246, 255, 170), n_cols=16, n_rows=8,
            glow_under=(48, 220, 255, 85),
        )
        d_a = ImageDraw.Draw(plane_a, "RGBA")
        # Faceted glacial crystal spires along back edge
        for px in range(128, STAGE_W, 256):
            d_a.polygon([(px - 36, 688), (px - 18, 495), (px + 4, 455), (px + 28, 520), (px + 38, 688)],
                        fill=(102, 188, 235, 228), outline=(22, 52, 86, 255))
            d_a.polygon([(px - 18, 495), (px + 4, 455), (px + 8, 688), (px - 16, 688)],
                        fill=(188, 240, 255, 155))

    elif theme_id == "spirit_temple":
        pb_arr = _make_sky_gradient(STAGE_H, STAGE_W, [
            (0.00, (24, 58, 128)),
            (0.35, (56, 122, 198)),
            (0.65, (128, 186, 238)),
            (0.84, (224, 212, 186)),
            (1.00, (148, 178, 218)),
        ])
        pb = Image.fromarray(pb_arr, mode="RGB").convert("RGBA")
        # Radiant celestial sunbeams
        rays = Image.new("RGBA", (STAGE_W, STAGE_H), (0, 0, 0, 0))
        dr = ImageDraw.Draw(rays, "RGBA")
        for rx in range(128, STAGE_W, 384):
            dr.polygon([(rx, 0), (rx + 120, 0), (rx + 280, 760), (rx + 90, 760)], fill=(255, 246, 205, 34))
        rays = rays.filter(ImageFilter.GaussianBlur(radius=10))
        pb.alpha_composite(rays)
        _draw_cel_clouds(pb, 560, 75, (250, 250, 255, 205), (178, 204, 236, 185), seed=555, count=20)
        _draw_cel_clouds(pb, 680, 45, (240, 246, 255, 220), (156, 186, 226, 205), seed=556, count=22)
        plane_b = pb.convert("RGB")

        plane_a = Image.new("RGBA", (STAGE_W, STAGE_H), (0, 0, 0, 0))
        _draw_perspective_floor(
            plane_a, 688, 1024,
            c_far=(214, 208, 196), c_near=(176, 168, 154),
            line_col=(118, 106, 92, 180), n_cols=16, n_rows=8,
            glow_under=(56, 198, 255, 72),
        )
        d_a = ImageDraw.Draw(plane_a, "RGBA")
        # Marble temple balustrade + grand Greek/Spirit columns
        for bx in range(0, STAGE_W, 64):
            d_a.rectangle((bx + 20, 640, bx + 44, 688), fill=(218, 212, 200, 255), outline=(64, 58, 52, 255), width=2)
        d_a.rectangle((0, 626, STAGE_W, 644), fill=(235, 228, 214, 255), outline=(64, 58, 52, 255), width=2)
        for cx in (256, 768, 1280, 1792):
            d_a.rectangle((cx - 32, 340, cx + 32, 688), fill=(224, 218, 204, 255), outline=(56, 50, 44, 255), width=3)
            d_a.rectangle((cx - 46, 322, cx + 46, 348), fill=(238, 226, 192, 255), outline=(56, 50, 44, 255), width=3)
            d_a.rectangle((cx - 12, 360, cx + 12, 668), fill=(56, 196, 255, 115))

    elif theme_id == "storm_coliseum":
        pb_arr = _make_sky_gradient(STAGE_H, STAGE_W, [
            (0.00, (12, 16, 28)),
            (0.35, (24, 34, 56)),
            (0.65, (42, 54, 82)),
            (0.85, (30, 38, 58)),
            (1.00, (14, 18, 28)),
        ])
        pb = Image.fromarray(pb_arr, mode="RGB").convert("RGBA")
        _draw_cel_clouds(pb, 290, 65, (68, 84, 118, 165), (26, 34, 56, 210), seed=808, count=20)
        d_b = ImageDraw.Draw(pb, "RGBA")
        # Distant ruined coliseum arches
        for ax in range(0, STAGE_W, 128):
            d_b.rectangle((ax, 490, ax + 128, 760), fill=(28, 34, 48, 255))
            d_b.pieslice((ax + 20, 525, ax + 108, 635), 180, 360, fill=(46, 60, 92, 255))
            d_b.rectangle((ax + 20, 580, ax + 108, 740), fill=(42, 54, 84, 255))
        # Dramatic frozen lightning bolts in far clouds
        for lx in (420, 1480):
            pts = [(lx, 120), (lx - 26, 240), (lx + 14, 295), (lx - 32, 430), (lx + 6, 520)]
            d_b.line(pts, fill=(140, 200, 255, 120), width=14)
            d_b.line(pts, fill=(235, 248, 255, 235), width=4)
        plane_b = pb.convert("RGB")

        plane_a = Image.new("RGBA", (STAGE_W, STAGE_H), (0, 0, 0, 0))
        _draw_perspective_floor(
            plane_a, 686, 1024,
            c_far=(82, 86, 98), c_near=(54, 58, 68),
            line_col=(22, 24, 32, 225), n_cols=16, n_rows=8,
        )
        d_a = ImageDraw.Draw(plane_a, "RGBA")
        # Iron arena chain-link fence & weathered stone pillars
        for fx in range(0, STAGE_W, 48):
            d_a.line((fx, 590, fx + 48, 686), fill=(42, 48, 60, 190), width=3)
            d_a.line((fx + 48, 590, fx, 686), fill=(42, 48, 60, 190), width=3)
        d_a.rectangle((0, 584, STAGE_W, 598), fill=(52, 58, 72, 255), outline=(14, 16, 24, 255), width=2)
        for px in (256, 768, 1280, 1792):
            d_a.rectangle((px - 28, 430, px + 28, 688), fill=(72, 76, 90, 255), outline=(14, 16, 24, 255), width=3)
            # Brazier fire bowl
            d_a.ellipse((px - 38, 372, px + 38, 444), fill=(255, 154, 42, 68))
            d_a.polygon([(px - 34, 430), (px + 34, 430), (px + 22, 456), (px - 22, 456)], fill=(44, 46, 56, 255))
            d_a.polygon([(px - 18, 430), (px, 382), (px + 18, 430)], fill=(255, 188, 56, 235))

    else:
        # Default: volcanic_caldera (焦热魔界 · 熔岩火山口)
        pb_arr = _make_sky_gradient(STAGE_H, STAGE_W, [
            (0.00, (18, 8, 28)),
            (0.28, (54, 14, 42)),
            (0.55, (128, 28, 34)),
            (0.76, (214, 78, 28)),
            (0.90, (248, 142, 38)),
            (1.00, (148, 34, 16)),
        ])
        pb = Image.fromarray(pb_arr, mode="RGB").convert("RGBA")
        _draw_cel_clouds(pb, 260, 62, (168, 58, 54, 125), (46, 16, 36, 175), seed=666, count=18)
        d_b = ImageDraw.Draw(pb, "RGBA")
        # Giant crimson Makai eclipse moon
        mx, my, mr = 1024, 330, 118
        for k in range(5, 0, -1):
            d_b.ellipse((mx - mr - k * 24, my - mr - k * 24, mx + mr + k * 24, my + mr + k * 24), fill=(255, 96, 32, 22))
        d_b.ellipse((mx - mr, my - mr, mx + mr, my + mr), fill=(255, 152, 68, 240))
        # Distant volcanic mountain range with glowing lava rivers (strictly periodic!)
        ridge_far = 610 - 150.0 * np.abs(_periodic_wave(x_rad, [(2, 0.55, 0.3), (5, 0.28, 1.4), (9, 0.17, 2.5)]))
        pts_far = [(int(x), int(ridge_far[x])) for x in range(0, STAGE_W, 8)] + [(STAGE_W, STAGE_H), (0, STAGE_H)]
        d_b.polygon(pts_far, fill=(44, 14, 24, 255))
        # Molten caldera glow vents on peaks (soft Gaussian blurred halo!)
        glow_ov = Image.new("RGBA", (STAGE_W, STAGE_H), (0, 0, 0, 0))
        dg = ImageDraw.Draw(glow_ov, "RGBA")
        for vx in (360, 1024, 1660):
            vy = int(ridge_far[vx % STAGE_W])
            dg.ellipse((vx - 95, vy - 55, vx + 95, vy + 55), fill=(255, 118, 28, 125))
            d_b.line((vx, vy, vx + 22, vy + 95, vx - 12, 740), fill=(255, 156, 38, 220), width=7)
        pb.alpha_composite(glow_ov.filter(ImageFilter.GaussianBlur(radius=26)))
        ridge_near = 690 - 82.0 * np.abs(_periodic_wave(x_rad, [(3, 0.50, 0.9), (7, 0.35, 0.2), (13, 0.15, 1.7)]))
        pts_near = [(int(x), int(ridge_near[x])) for x in range(0, STAGE_W, 8)] + [(STAGE_W, STAGE_H), (0, STAGE_H)]
        d_b.polygon(pts_near, fill=(26, 10, 18, 255))
        # Boiling magma sea below horizon
        d_b.rectangle((0, 740, STAGE_W, STAGE_H), fill=(215, 68, 18, 255))
        for ly in range(760, STAGE_H, 28):
            d_b.line((0, ly, STAGE_W, ly), fill=(255, 178, 52, 180), width=5)
        plane_b = pb.convert("RGB")

        # Plane A: Obsidian demon bridge battle floor with glowing magma fissures & carved obsidian obelisks
        plane_a = Image.new("RGBA", (STAGE_W, STAGE_H), (0, 0, 0, 0))
        _draw_perspective_floor(
            plane_a, 686, 1024,
            c_far=(58, 38, 44), c_near=(34, 22, 28),
            line_col=(16, 10, 16, 235), n_cols=16, n_rows=8,
            glow_under=(255, 96, 24, 145),
        )
        d_a = ImageDraw.Draw(plane_a, "RGBA")
        # Jagged obsidian bridge parapet + carved rune obelisks
        for bx in range(0, STAGE_W, 128):
            d_a.polygon([(bx + 12, 686), (bx + 26, 636), (bx + 102, 636), (bx + 116, 686)],
                        fill=(48, 30, 38, 255), outline=(14, 8, 14, 255))
            d_a.line((bx + 32, 650, bx + 96, 650), fill=(255, 118, 32, 195), width=3)
        for px in (256, 768, 1280, 1792):
            d_a.polygon([(px - 32, 686), (px - 22, 430), (px, 382), (px + 22, 430), (px + 32, 686)],
                        fill=(42, 24, 34, 255), outline=(12, 6, 12, 255))
            # Glowing crimson/amber demonic rune carved down the center
            d_a.line((px, 436, px, 658), fill=(255, 110, 28, 225), width=5)
            d_a.ellipse((px - 14, 470, px + 14, 498), outline=(255, 172, 54, 240), width=3)
            d_a.ellipse((px - 10, 548, px + 10, 568), outline=(255, 172, 54, 240), width=3)

    thumb = generate_thumbnail(plane_b, plane_a)
    return plane_b, plane_a, thumb


def generate_thumbnail(plane_b: Image.Image, plane_a: Image.Image | None = None, size: tuple[int, int] = (320, 180)) -> Image.Image:
    """Render a representative 16:9 battle-viewport crop from Plane B + Plane A."""
    b = plane_b.convert("RGBA").resize((STAGE_W, STAGE_H), Image.Resampling.LANCZOS)
    if plane_a is not None:
        a = plane_a.convert("RGBA").resize((STAGE_W, STAGE_H), Image.Resampling.LANCZOS)
        b.alpha_composite(a)
    # Active MD viewport is 1280x768 inside 2048x1024 starting at y=224 (nt_y=56..248)
    crop = b.crop((384, 224, 1664, 992))
    return crop.convert("RGB").resize(size, Image.Resampling.LANCZOS)


def make_seamless_horizontal(img: Image.Image, blend_px: int = 96) -> Image.Image:
    """Cosine-feathered horizontal wrap continuity so GL_REPEAT has zero visible seam."""
    arr = np.array(img, dtype=np.float32)
    w = arr.shape[1]
    bw = max(8, min(blend_px, w // 4))
    out = arr.copy()
    t = 0.5 * (1.0 - np.cos(np.linspace(0.0, math.pi, bw, dtype=np.float32)))  # 0..1
    t = t[None, :, None]
    left_strip = arr[:, :bw, :]
    right_strip = arr[:, w - bw :, :]
    # Cross-fade left and right edges symmetrically across the wrap boundary
    blended_l = left_strip * (0.5 + 0.5 * t) + right_strip[:, ::-1, :] * (0.5 - 0.5 * t)
    blended_r = right_strip * (0.5 + 0.5 * t[:, ::-1, :]) + left_strip[:, ::-1, :] * (0.5 - 0.5 * t[:, ::-1, :])
    out[:, :bw, :] = blended_l
    out[:, w - bw :, :] = blended_r
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), mode=img.mode)


def strip_sky_background(img: Image.Image, mode: str = "auto", tolerance: int = 38) -> Image.Image:
    """Flood-fill contiguous sky from the top border of Plane A so Plane B shows through cleanly."""
    rgba = img.convert("RGBA")
    arr = np.array(rgba, dtype=np.uint8)
    h, w, _ = arr.shape
    tol = max(4, min(140, int(tolerance)))

    if mode == "white":
        seed_rgb = np.array([255, 255, 255], dtype=np.int16)
    elif mode == "green":
        seed_rgb = np.array([0, 255, 0], dtype=np.int16)
    elif mode == "magenta":
        seed_rgb = np.array([255, 0, 255], dtype=np.int16)
    else:
        # Sample median RGB of top 6 rows
        top_strip = arr[: min(6, h), :, :3].reshape(-1, 3)
        seed_rgb = np.median(top_strip, axis=0).astype(np.int16)

    rgb = arr[:, :, :3].astype(np.int16)
    dist = np.max(np.abs(rgb - seed_rgb[None, None, :]), axis=2)
    # Only allow flood-fill in upper 70% of texture so we never accidentally eat the battle floor!
    floor_guard = int(h * 0.72)
    cand = (dist <= tol) & (np.arange(h)[:, None] < floor_guard)

    visited = np.zeros((h, w), dtype=bool)
    q: deque[tuple[int, int]] = deque()
    for x in range(w):
        if cand[0, x]:
            visited[0, x] = True
            q.append((0, x))
    while q:
        cy, cx = q.popleft()
        for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
            if 0 <= ny < floor_guard and 0 <= nx < w and not visited[ny, nx] and cand[ny, nx]:
                visited[ny, nx] = True
                q.append((ny, nx))

    arr[visited, 3] = 0
    return Image.fromarray(arr, mode="RGBA")


def grade_stage_image(
    img: Image.Image,
    *,
    brightness: float = 1.0,
    contrast: float = 1.0,
    saturation: float = 1.0,
    tint: tuple[float, float, float] = (1.0, 1.0, 1.0),
) -> Image.Image:
    has_alpha = img.mode == "RGBA"
    alpha = img.getchannel("A") if has_alpha else None
    rgb = img.convert("RGB")
    if abs(brightness - 1.0) > 1e-3:
        rgb = ImageEnhance.Brightness(rgb).enhance(max(0.1, min(2.5, brightness)))
    if abs(contrast - 1.0) > 1e-3:
        rgb = ImageEnhance.Contrast(rgb).enhance(max(0.1, min(2.5, contrast)))
    if abs(saturation - 1.0) > 1e-3:
        rgb = ImageEnhance.Color(rgb).enhance(max(0.0, min(2.5, saturation)))
    if any(abs(t - 1.0) > 1e-3 for t in tint):
        arr = np.array(rgb, dtype=np.float32)
        arr[:, :, 0] *= float(tint[0])
        arr[:, :, 1] *= float(tint[1])
        arr[:, :, 2] *= float(tint[2])
        rgb = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")
    if has_alpha and alpha is not None:
        out = rgb.convert("RGBA")
        out.putalpha(alpha)
        return out
    return rgb


def render_safe_zone_blueprint(width: int = STAGE_W, height: int = STAGE_H) -> Image.Image:
    """Zero-ROM-asset 2048x1024 composition safe-zone & lane coordinate guide for artists & AI."""
    img = Image.new("RGBA", (width, height), (14, 18, 32, 255))
    d = ImageDraw.Draw(img, "RGBA")
    sx = width / float(STAGE_W)
    sy = height / float(STAGE_H)

    # Grid lines every 128px (32 MD px)
    for gx in range(0, STAGE_W, 128):
        x = int(gx * sx)
        d.line((x, 0, x, height), fill=(52, 68, 108, 90), width=1)
    for gy in range(0, STAGE_H, 64):
        y = int(gy * sy)
        d.line((0, y, width, y), fill=(52, 68, 108, 90), width=1)

    # Top HUD occlusion zone (y=0..224)
    d.rectangle((0, 0, width, int(224 * sy)), fill=(239, 68, 68, 42))
    d.line((0, int(224 * sy), width, int(224 * sy)), fill=(248, 113, 113, 210), width=3)

    # Mid Panorama / Sky Safe Zone (y=224..686)
    d.rectangle((0, int(224 * sy), width, int(686 * sy)), fill=(56, 189, 248, 22))

    # Back Lane Floor (y=686..790)
    d.rectangle((0, int(686 * sy), width, int(790 * sy)), fill=(168, 85, 247, 45))
    d.line((0, int(686 * sy), width, int(686 * sy)), fill=(192, 132, 252, 220), width=3)

    # Front Lane Main Battle Floor (y=790..948)
    d.rectangle((0, int(790 * sy), width, int(948 * sy)), fill=(34, 197, 94, 48))
    d.line((0, int(790 * sy), width, int(790 * sy)), fill=(74, 222, 128, 220), width=3)
    d.line((0, int(948 * sy), width, int(948 * sy)), fill=(250, 204, 21, 210), width=3)

    # Center Active 1280x768 Viewport Frame
    d.rectangle((int(384 * sx), int(224 * sy), int(1664 * sx), int(992 * sy)), outline=(250, 204, 21, 220), width=4)

    # Wrap Seam Warning Strips (Left & Right 64px)
    d.rectangle((0, 0, int(64 * sx), height), fill=(251, 146, 60, 48))
    d.rectangle((int((STAGE_W - 64) * sx), 0, width, height), fill=(251, 146, 60, 48))

    # Clear ASCII labels
    d.text((int(400 * sx), int(90 * sy)), "HUD / TOP SKY SAFE AREA (y=0..224) - Keep Plane A transparent here!", fill=(254, 202, 202, 255))
    d.text((int(400 * sx), int(430 * sy)), "MID PANORAMA SKY & BACKDROP (y=224..686) - Plane B sky + Plane A pillars/arches", fill=(186, 230, 253, 255))
    d.text((int(400 * sx), int(725 * sy)), "BACK LANE FLOOR (y=686..790) - Rear Fighters Stand Here", fill=(233, 213, 255, 255))
    d.text((int(400 * sx), int(855 * sy)), "FRONT LANE MAIN BATTLE FLOOR (y=790..948) - Primary Combat Footline", fill=(187, 247, 208, 255))
    d.text((int(400 * sx), int(964 * sy)), "NEAR FOREGROUND APRON (y=948..1024) | YELLOW BOX = 1280x768 VIEWPORT", fill=(254, 240, 138, 255))
    return img


def measure_horizontal_seam_delta(img: Image.Image) -> float:
    """Measure mean absolute RGB difference between leftmost and rightmost columns (0..255)."""
    arr = np.array(img.convert("RGB"), dtype=np.float32)
    return float(np.mean(np.abs(arr[:, 0, :] - arr[:, -1, :])))


def generate_theme_bgm_wav(theme_id: str, duration_sec: float = 8.0, sample_rate: int = 44100) -> bytes:
    """Synthesize a clean, seamless 16-bit 44.1kHz stereo looping arcade/synth BGM WAV (0 external assets!)."""
    n = int(duration_sec * sample_rate)
    t = np.arange(n, dtype=np.float32) / float(sample_rate)
    # Pick musical scale & tempo per theme
    scales: dict[str, tuple[float, list[float], list[float]]] = {
        "volcanic_caldera": (132.0, [110.0, 116.54, 130.81, 146.83, 164.81, 174.61], [220.0, 261.63, 293.66, 329.63, 349.23, 329.63, 293.66, 233.08]),
        "cyber_rooftop":    (128.0, [98.0, 98.0, 116.54, 130.81, 146.83, 130.81], [392.0, 466.16, 523.25, 587.33, 523.25, 466.16, 392.0, 349.23]),
        "moonlit_shrine":   (108.0, [130.81, 146.83, 164.81, 196.0, 220.0, 196.0], [523.25, 587.33, 659.25, 783.99, 659.25, 587.33, 523.25, 440.0]),
        "glacial_citadel":  (116.0, [123.47, 146.83, 164.81, 185.0, 146.83, 123.47], [493.88, 587.33, 659.25, 739.99, 659.25, 587.33, 493.88, 440.0]),
        "spirit_temple":    (120.0, [130.81, 164.81, 196.0, 246.94, 196.0, 164.81], [523.25, 659.25, 783.99, 987.77, 783.99, 659.25, 587.33, 523.25]),
        "storm_coliseum":   (144.0, [82.41, 82.41, 98.0, 110.0, 123.47, 98.0], [329.63, 392.0, 440.0, 493.88, 440.0, 392.0, 329.63, 293.66]),
    }
    bpm, bass_notes, lead_notes = scales.get(theme_id, scales["volcanic_caldera"])
    # Quantize exact bar cycles to duration_sec so loop boundary is phase-continuous
    steps = 32
    step_len = duration_sec / float(steps)
    step_idx = np.minimum(steps - 1, (t / step_len).astype(np.int32))
    step_local = (t - step_idx * step_len) / step_len

    # Driving FM-style bass + arpeggio lead + crisp electronic kick/hihat
    bass_freq = np.array([bass_notes[i % len(bass_notes)] for i in range(steps)], dtype=np.float32)[step_idx]
    lead_freq = np.array([lead_notes[i % len(lead_notes)] for i in range(steps)], dtype=np.float32)[step_idx]
    b_phase = np.cumsum(2.0 * math.pi * bass_freq / sample_rate)
    l_phase = np.cumsum(2.0 * math.pi * lead_freq / sample_rate)

    b_env = np.exp(-step_local * 4.5)
    l_env = np.exp(-step_local * 3.2) * (0.65 + 0.35 * ((step_idx % 2) == 0))
    bass = np.tanh(np.sin(b_phase + 0.8 * np.sin(2.0 * b_phase)) * 1.6) * b_env * 0.28
    lead = (np.sin(l_phase) * 0.65 + np.sin(2.0 * l_phase) * 0.22 + np.sin(3.0 * l_phase) * 0.13) * l_env * 0.18

    # Kick on beats (every 4 steps)
    beat_local = np.where((step_idx % 4) == 0, step_local, 1.0)
    kick = np.sin(2.0 * math.pi * (120.0 * np.exp(-beat_local * 14.0) + 42.0) * beat_local * step_len) * np.exp(-beat_local * 12.0) * 0.30

    left = bass + kick + lead * 0.92 + np.roll(lead, 320) * 0.14
    right = bass + kick + lead * 0.88 + np.roll(lead, 510) * 0.16

    # Short 20ms crossfade at loop seam for zero click
    xf = min(882, n // 8)
    fade = np.linspace(0.0, 1.0, xf, dtype=np.float32)
    left[:xf] *= fade
    left[-xf:] *= fade[::-1]
    right[:xf] *= fade
    right[-xf:] *= fade[::-1]

    stereo = np.stack([left, right], axis=1)
    pcm = np.clip(stereo * 28000.0, -32767, 32767).astype("<i2")

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()
