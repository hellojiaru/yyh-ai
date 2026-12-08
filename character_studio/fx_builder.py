# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""100% Standalone, IP-Clean Mega Drive FX & 1:1 Character-Own Clone Bank Builder (v1.4).

Supports:
  - 8 fully customizable FX sprite slots (proj_orb, slash_wave, diag_bolt, ground_sigil,
    sky_pillar, heal_pillar, blink_column, impact_burst) with 6 rich visual styles
    (lightning, flame, frost, sword, shadow, holy) OR user-painted / PNG-imported custom pixels!
  - 1:1 full-size glowing phantom clones synthesized from the character's OWN sprite frames.
  - 7 independent per-skill FX Hitbox & FX Animation slots (FX_ANIM_SKILL_0..6, IDs 82..88)
    so every skill slot has its own damage, authentic Treasure hit_effect, box_scale, and bound FX sprite!
  - Relocated FX tables @ 0x002C2000 (Meta), 0x002C3000 (Anim), 0x002C4000 (Hitbox),
    and 64 KB FX+Clone Tile Bank @ 0x002C8000 (<= 2048 tiles).
"""
from __future__ import annotations

import io
import math
import struct
from typing import Any

import numpy as np
try:
    from PIL import Image
except ImportError:
    Image = None  # type: ignore[assignment]

from .md_vdp import (
    CANVAS_H,
    CANVAS_W,
    encode_col_major_4bpp,
    rgba_to_indexed_exact_or_nearest,
)

# Palette-adaptive FX color indices (work cleanly with any HUD-safe 16-color palette!)
C_WHT = 2   # Pure white hot core
C_RED = 3   # Accent red / fire core
C_ORG = 4   # Accent orange
C_GLD = 5   # Bright gold
C_HI  = 7   # High-contrast energy bright
C_DRK = 8   # Deep energy shadow
C_MID = 10  # Mid energy tone
C_ARC = 11  # Electric / aura arc

# 8 editable FX visual sprite slots
FX_SPRITE_SPECS: list[dict[str, Any]] = [
    {"key": "proj_orb",     "name": "气功弹 / 波动炮",  "w": 32, "h": 32, "ms_a": 80, "ms_b": 81, "cy_off": 0,   "base_hw": 13, "base_hh": 13},
    {"key": "slash_wave",   "name": "斩击波 / 冲击浪",  "w": 48, "h": 32, "ms_a": 74, "ms_b": 75, "cy_off": 0,   "base_hw": 18, "base_hh": 13},
    {"key": "diag_bolt",    "name": "斜光矢 / 飞刃弹",  "w": 32, "h": 32, "ms_a": 66, "ms_b": 67, "cy_off": 0,   "base_hw": 13, "base_hh": 13},
    {"key": "ground_sigil", "name": "地面预警法阵",     "w": 32, "h": 16, "ms_a": 62, "ms_b": 63, "cy_off": 0,   "base_hw": 15, "base_hh": 8},
    {"key": "sky_pillar",   "name": "天雷柱 / 光柱",    "w": 16, "h": 64, "ms_a": 64, "ms_b": 65, "cy_off": 0,   "base_hw": 12, "base_hh": 30},
    {"key": "heal_pillar",  "name": "光环柱 / 爆破波",  "w": 48, "h": 64, "ms_a": 68, "ms_b": 69, "cy_off": -18, "base_hw": 20, "base_hh": 24},
    {"key": "blink_column", "name": "瞬身残影柱",       "w": 32, "h": 64, "ms_a": 76, "ms_b": 77, "cy_off": -20, "base_hw": 14, "base_hh": 26},
    {"key": "impact_burst", "name": "蓄力爆闪 / 火花",  "w": 32, "h": 32, "ms_a": 78, "ms_b": 79, "cy_off": 0,   "base_hw": 14, "base_hh": 14},
    {"key": "super_impact", "name": "超杀终结特效",     "w": 96, "h": 96, "ms_a": 88, "ms_b": 89, "cy_off": 0,   "base_hw": 21, "base_hh": 21},
]
FX_SPEC_BY_KEY: dict[str, dict[str, Any]] = {s["key"]: s for s in FX_SPRITE_SPECS}

FX_STYLE_CATALOG: list[dict[str, str]] = [
    {"id": "lightning", "label": "⚡ 雷霆电光", "desc": "锯齿电弧、脉冲法阵与锋利雷枪"},
    {"id": "flame",     "label": "🔥 烈焰爆炎", "desc": "炽热火球、升腾炎柱与烈火弯月斩"},
    {"id": "frost",     "label": "❄️ 寒冰晶刺", "desc": "六角冰晶、尖锐冰锥与寒霜裂柱"},
    {"id": "sword",     "label": "⚔️ 凌厉剑气", "desc": "交叉剑芒、落剑光柱与疾风剑刃"},
    {"id": "shadow",    "label": "🌑 暗影魔气", "desc": "漩涡暗球、幽冥魔柱与暗蚀波纹"},
    {"id": "holy",      "label": "✨ 圣光灵能", "desc": "璀璨圣球、十字星芒与圣环天柱"},
]
FX_STYLE_IDS: set[str] = {s["id"] for s in FX_STYLE_CATALOG}

# Authentic Treasure ROM attack_hdr presets (verified directly from 0x0D9A3A..0x0DA000!)
HIT_EFFECT_PRESETS: dict[str, dict[str, Any]] = {
    "light":      {"label": "轻硬直 (可连段)", "hit_prop": 0x1C, "hit_flag": 0x10, "stun_mult": 0.4},
    "heavy":      {"label": "重硬直 (强击退)", "hit_prop": 0x1D, "hit_flag": 0x10, "stun_mult": 0.5},
    "knockdown":  {"label": "吹飞倒地",        "hit_prop": 0x1E, "hit_flag": 0x15, "stun_mult": 0.6},
    "launch":     {"label": "挑空弹飞",        "hit_prop": 0x1E, "hit_flag": 0x25, "stun_mult": 0.6},
    "stun_heavy": {"label": "强削防 / 高眩晕", "hit_prop": 0x1E, "hit_flag": 0x10, "stun_mult": 1.0},
}

BOX_SCALE_MULT: dict[str, float] = {
    "small":  0.75,
    "normal": 1.00,
    "large":  1.30,
    "huge":   1.60,
}

# Fixed FX Anim IDs inside extended FX table (0x002C3000)
FX_ANIM_SIGIL = 72
FX_ANIM_PILLAR = 73
FX_ANIM_DIAG = 74
FX_ANIM_CLONE_CAST = 75
FX_ANIM_HEAL_PILLAR = 76
FX_ANIM_CLONE_DASH = 77
FX_ANIM_CLAW_WAVE = 78
FX_ANIM_BLINK_BOLT = 79
FX_ANIM_IMPACT_BURST = 80
FX_ANIM_PILLAR_VIS = 81
# 7 dedicated dynamic per-skill attack FX animations (82..88)
FX_ANIM_SKILL_BASE = 82  # 82 + slot_idx (0..6)
FX_ANIM_SUPER_FINISH = 95  # super_storm sprite with a knockdown hitbox
FX_ANIM_SUPER_VISUAL = 96  # same sprite with no attack box
FX_ANIM_SUPER_IMPACT_VISUAL = 97  # large finisher graphic without a hitbox
FX_ANIM_BODY_BOMBS_VISUAL = 98  # paired bomb burst, damage is applied by the matching melee hit
BODY_BOMB_ORBIT_META = 90
BODY_BOMB_ORBIT_STEPS = 16
BODY_BOMB_SPIKED_STEPS = 32
BODY_BOMB_SPIKED_TILES = 4
BODY_BOMB_ORBIT_VRAM = 0x36     # Reserve the last ten tiles in the body page for the overlays.
BODY_BOMB_BLAST_TICKS = (4, 6, 7, 6, 5)
# Overcharge Giant Spirit Gun FX animations (89..94): Lv9 (80x80), Lv10 (96x96), Lv11 MAX (128x128)
FX_ANIM_OVERCHARGE_LV9 = 89
FX_ANIM_OVERCHARGE_LV10 = 90
FX_ANIM_OVERCHARGE_LV11 = 91
FX_ANIM_OVERCHARGE_CHG_LV9 = 92
FX_ANIM_OVERCHARGE_CHG_LV10 = 93
FX_ANIM_OVERCHARGE_CHG_LV11 = 94


FX_SYMMETRY_MODES: tuple[str, ...] = ("none", "h_mirror", "hv_quad")


def default_fx_config() -> dict[str, Any]:
    return {
        "global_style": "lightning",
        "slot_styles": {s["key"]: "lightning" for s in FX_SPRITE_SPECS},
        "slot_symmetry": {s["key"]: "none" for s in FX_SPRITE_SPECS},
    }


def normalize_fx_config(fx_cfg: dict[str, Any] | None) -> dict[str, Any]:
    out = default_fx_config()
    if isinstance(fx_cfg, dict):
        gs = str(fx_cfg.get("global_style") or "lightning")
        if gs in FX_STYLE_IDS:
            out["global_style"] = gs
        ss = fx_cfg.get("slot_styles")
        if isinstance(ss, dict):
            for s in FX_SPRITE_SPECS:
                k = s["key"]
                v = str(ss.get(k) or out["global_style"])
                out["slot_styles"][k] = v if v in FX_STYLE_IDS else out["global_style"]
        else:
            for s in FX_SPRITE_SPECS:
                out["slot_styles"][s["key"]] = out["global_style"]
        sym = fx_cfg.get("slot_symmetry")
        if isinstance(sym, dict):
            for s in FX_SPRITE_SPECS:
                k = s["key"]
                sv = str(sym.get(k) or "none").strip().lower()
                out["slot_symmetry"][k] = sv if sv in FX_SYMMETRY_MODES else "none"
    out["slot_symmetry"]["super_impact"] = "hv_quad"
    return out


def _style_colors(style: str) -> tuple[int, int, int, int, int]:
    """Return (core, bright, mid, edge, dark) CRAM color indices tailored to each FX theme."""
    if style == "flame":
        return (C_WHT, C_GLD, C_ORG, C_RED, C_DRK)
    if style == "frost":
        return (C_WHT, C_HI, C_ARC, C_MID, C_DRK)
    if style == "sword":
        return (C_WHT, C_HI, C_GLD, C_ARC, C_DRK)
    if style == "shadow":
        return (C_HI, C_MID, C_DRK, C_RED, 1)
    if style == "holy":
        return (C_WHT, C_GLD, C_HI, C_ORG, C_MID)
    # lightning (default)
    return (C_WHT, C_GLD, C_ARC, C_HI, C_DRK)


def _draw_jagged_line(
    c: np.ndarray,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    color: int,
    *,
    thickness: int = 1,
    jitter: int = 1,
    seed: int = 0,
) -> None:
    h, w = c.shape
    rng = np.random.default_rng(seed)
    steps = max(2, int(math.hypot(x1 - x0, y1 - y0)))
    r = thickness // 2
    for i in range(steps + 1):
        t = i / steps
        jx = int(rng.integers(-jitter, jitter + 1)) if (jitter > 0 and 0 < i < steps) else 0
        jy = int(rng.integers(-jitter, jitter + 1)) if (jitter > 0 and 0 < i < steps) else 0
        px = int(round(x0 + (x1 - x0) * t)) + jx
        py = int(round(y0 + (y1 - y0) * t)) + jy
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                nx, ny = px + dx, py + dy
                if 0 <= nx < w and 0 <= ny < h:
                    c[ny, nx] = color


def _gen_proj_orb(w: int, h: int, style: str, seed: int) -> np.ndarray:
    c = np.zeros((h, w), dtype=np.uint8)
    core, hi, mid, edge, drk = _style_colors(style)
    cx, cy = w * 0.56, h * 0.5 - 0.5

    if style == "sword":
        # Spinning / forward-piercing energy blade spear
        for y in range(h):
            dy = abs(y - cy)
            for x in range(w):
                if x < 3:
                    continue
                span = max(0.0, (1.0 - abs(x - w * 0.62) / (w * 0.45)) * 10.5)
                if dy <= span:
                    if dy <= 2.0 and x >= 10:
                        c[y, x] = core
                    elif dy <= span * 0.55:
                        c[y, x] = hi if (x + y + seed) % 2 == 0 else mid
                    else:
                        c[y, x] = edge
        _draw_jagged_line(c, 2, int(cy), w - 2, int(cy), core, thickness=1, jitter=0, seed=seed)
        return c

    if style == "frost":
        # Hexagonal / crystalline ice shard orb
        for y in range(h):
            for x in range(w):
                dx, dy = (x - cx), (y - cy)
                ang = math.atan2(dy, dx)
                rad = math.hypot(dx, dy) / (1.0 + 0.25 * math.cos(ang * 6.0 + seed * 0.4))
                if rad <= 11.5:
                    if rad <= 3.5:
                        c[y, x] = core
                    elif rad <= 6.8:
                        c[y, x] = hi
                    elif rad <= 9.5:
                        c[y, x] = mid if (x + y) % 2 == 0 else edge
                    else:
                        c[y, x] = drk
        return c

    # Energy orb / comet fireball / shadow vortex / holy sun with directional tail to the left
    for y in range(h):
        for x in range(w):
            dx, dy = x - cx, y - cy
            r = math.hypot(dx, dy)
            ang = math.atan2(dy, dx)
            if style == "flame":
                wob = 1.0 + 0.22 * math.sin(ang * 5.0 + seed)
                tail = max(0.0, (-dx) * 0.55) if dx < 0 else 0.0
                eff = math.hypot(dx * 0.72, dy) / wob - tail * 0.16
            elif style == "shadow":
                swirl = 1.0 + 0.28 * math.sin(ang * 3.0 + r * 0.45 + seed)
                eff = r / swirl
            elif style == "holy":
                star = 1.0 + 0.34 * max(abs(math.cos(ang)), abs(math.sin(ang)))
                eff = r / star
            else:  # lightning
                wob = 1.0 + 0.20 * math.cos(ang * 7.0 + seed)
                eff = r / wob
            if eff <= 11.5:
                if eff <= 3.4:
                    c[y, x] = core
                elif eff <= 6.4:
                    c[y, x] = hi
                elif eff <= 9.2:
                    c[y, x] = mid if (x + y + seed) % 2 == 0 else edge
                else:
                    c[y, x] = drk if (x + y) % 2 == 0 else edge
            elif dx < 0 and abs(dy) <= max(1.0, 8.0 + dx * 0.42) and (x + y + seed) % 2 == 0:
                c[y, x] = mid if abs(dy) <= 3.5 else drk
    if style == "lightning":
        _draw_jagged_line(c, 2, int(cy) - 4, w - 4, int(cy) + 2, core, thickness=1, jitter=2, seed=seed + 3)
    return c


def _gen_sky_pillar(w: int, h: int, style: str, seed: int) -> np.ndarray:
    c = np.zeros((h, w), dtype=np.uint8)
    core, hi, mid, edge, drk = _style_colors(style)
    cx = w // 2
    rng = np.random.default_rng(seed)

    if style == "sword":
        # Giant descending luminous blade column
        for y in range(h):
            taper = 1.0 if y < h - 12 else max(0.15, (h - y) / 12.0)
            hw = 5.5 * taper
            for x in range(w):
                d = abs(x - cx)
                if d <= hw:
                    c[y, x] = core if d <= 1.8 else (hi if d <= 3.4 else edge)
        # Crossguard near top
        c[6:10, 1 : w - 1] = hi
        c[7:9, 2 : w - 2] = core
        return c

    for y in range(h):
        if style == "flame":
            wob = math.sin(y * 0.32 + seed) * 2.1
            rad = 6.2 + 1.2 * math.sin(y * 0.22 + seed)
        elif style == "frost":
            wob = 0.0
            rad = 6.2 if (y % 8 < 5) else 4.2
        elif style == "shadow":
            wob = math.cos(y * 0.38 + seed) * 2.4
            rad = 6.0
        elif style == "holy":
            wob = 0.0
            rad = 6.6
        else:
            wob = math.sin(y * 0.25 + seed) * 1.4
            rad = 6.4
        for x in range(w):
            d = abs(x - (cx + wob))
            if d <= rad:
                if d <= 2.2:
                    c[y, x] = core
                elif d <= 3.8:
                    c[y, x] = hi
                elif d <= 5.2:
                    c[y, x] = mid
                else:
                    c[y, x] = edge if (x + y) % 2 == 0 else drk
    if style in ("lightning", "shadow"):
        _draw_jagged_line(c, 1, 0, w - 2, h - 1, mid, thickness=1, jitter=2, seed=seed + 1)
        _draw_jagged_line(c, cx, 0, cx, h - 1, core, thickness=1, jitter=1, seed=seed + 2)
    elif style == "flame":
        for sy in range(4, h - 4, 7):
            c[sy, 0 : w] = np.where((c[sy, :] == 0) & (rng.random(w) > 0.65), hi, c[sy, :])
    return c


def _gen_ground_sigil(w: int, h: int, style: str, seed: int) -> np.ndarray:
    c = np.zeros((h, w), dtype=np.uint8)
    core, hi, mid, edge, drk = _style_colors(style)
    cx, cy = w / 2.0 - 0.5, h / 2.0 - 0.5
    rx, ry = w * 0.46, h * 0.42
    for y in range(h):
        for x in range(w):
            nd = math.hypot((x - cx) / rx, (y - cy) / ry)
            if 0.66 <= nd <= 1.05:
                c[y, x] = (core if (x + y + seed) % 3 == 0 else hi) if 0.78 <= nd <= 0.94 else mid
            elif nd <= 0.36:
                c[y, x] = core if nd <= 0.18 else edge
    _draw_jagged_line(c, 2, h // 2, w - 3, h // 2, mid, thickness=1, jitter=1 if style == "lightning" else 0, seed=seed)
    if style in ("holy", "sword", "frost"):
        _draw_jagged_line(c, w // 2, 1, w // 2, h - 2, core, thickness=1, jitter=0, seed=seed + 1)
    return c


def _gen_diag_bolt(w: int, h: int, style: str, seed: int) -> np.ndarray:
    c = np.zeros((h, w), dtype=np.uint8)
    core, hi, mid, edge, drk = _style_colors(style)
    jit = 1 if style in ("lightning", "flame", "shadow") else 0
    _draw_jagged_line(c, 3, 3, w - 5, h - 5, drk, thickness=7, jitter=jit, seed=seed)
    _draw_jagged_line(c, 4, 4, w - 4, h - 4, mid, thickness=5, jitter=jit, seed=seed + 1)
    _draw_jagged_line(c, w - 12, h - 5, w - 3, h - 3, edge, thickness=3, jitter=0, seed=seed + 2)
    _draw_jagged_line(c, w - 5, h - 12, w - 3, h - 3, edge, thickness=3, jitter=0, seed=seed + 3)
    _draw_jagged_line(c, 5, 5, w - 3, h - 3, hi, thickness=3, jitter=jit, seed=seed + 4)
    _draw_jagged_line(c, 6, 6, w - 3, h - 3, core, thickness=1, jitter=0, seed=seed + 5)
    return c


def _gen_heal_pillar(w: int, h: int, style: str, seed: int) -> np.ndarray:
    c = np.zeros((h, w), dtype=np.uint8)
    core, hi, mid, edge, drk = _style_colors(style)
    cx = w / 2.0 - 0.5
    for y in range(2, h - 2):
        rad = 14.0 + 4.0 * math.sin(y * 0.16 + seed)
        for x in range(w):
            d = abs(x - cx)
            if d <= rad:
                band = math.sin(y * 0.35 + (x - cx) * 0.25 + seed * 1.7)
                if band > 0.56 and d <= rad - 1:
                    c[y, x] = core if band > 0.84 else hi
                elif d >= rad - 3.0:
                    c[y, x] = edge if (x + y) % 2 == 0 else hi
                elif (x + y + seed) % 3 == 0 and d <= rad * 0.65:
                    c[y, x] = mid
    for y in range(h - 14, h - 1):
        for x in range(2, w - 2):
            nd = math.hypot((x - cx) / 20.0, (y - (h - 7.5)) / 5.5)
            if 0.68 <= nd <= 1.05:
                c[y, x] = core if 0.80 <= nd <= 0.92 else hi
    return c


def _gen_slash_wave(w: int, h: int, style: str, seed: int) -> np.ndarray:
    c = np.zeros((h, w), dtype=np.uint8)
    core, hi, mid, edge, drk = _style_colors(style)
    cy = h / 2.0 - 0.5
    for y in range(h):
        ny = (y - cy) / (h * 0.46)
        if abs(ny) > 1.0:
            continue
        curve = 18.0 if style != "sword" else 22.0
        front_x = (w - 4) - curve * (ny * ny)
        thick = 15.0 if style == "flame" else 13.0
        back_x = front_x - (thick * (1.0 - 0.55 * ny * ny))
        for x in range(w):
            if back_x <= x <= front_x:
                t = (x - back_x) / max(1.0, front_x - back_x)
                if t >= 0.78:
                    c[y, x] = core
                elif t >= 0.50:
                    c[y, x] = hi if (x + y + seed) % 3 != 0 else edge
                elif t >= 0.22:
                    c[y, x] = mid
                else:
                    c[y, x] = drk if (x + y) % 2 == 0 else 0
    return c


def _gen_blink_column(w: int, h: int, style: str, seed: int) -> np.ndarray:
    c = np.zeros((h, w), dtype=np.uint8)
    core, hi, mid, edge, drk = _style_colors(style)
    cx = w / 2.0 - 0.5
    for y in range(h):
        rad = 11.0 + 2.5 * math.sin(y * 0.28 + seed)
        for x in range(w):
            d = abs(x - cx)
            if d <= rad:
                if d <= 2.5:
                    c[y, x] = core
                elif d <= 5.5:
                    c[y, x] = edge if (x + y + seed) % 2 == 0 else hi
                elif d <= 8.5:
                    c[y, x] = mid
                else:
                    c[y, x] = drk if (x + y) % 2 == 0 else 0
    return c


def _gen_impact_burst(w: int, h: int, style: str, seed: int) -> np.ndarray:
    c = np.zeros((h, w), dtype=np.uint8)
    core, hi, mid, edge, drk = _style_colors(style)
    cx, cy = w / 2.0 - 0.5, h / 2.0 - 0.5
    rays = 4.0 if style in ("holy", "sword") else (6.0 if style in ("frost", "lightning") else 5.0)
    for y in range(h):
        for x in range(w):
            r = math.hypot(x - cx, y - cy)
            ang = math.atan2(y - cy, x - cx)
            spike = 1.0 + 0.38 * math.cos(ang * rays + seed)
            eff = r / spike
            if eff <= 3.5:
                c[y, x] = core
            elif eff <= 6.5:
                c[y, x] = hi
            elif eff <= 9.5:
                c[y, x] = mid if (x + y) % 2 == 0 else edge
            elif eff <= 11.5 and (x + y + seed) % 3 == 0:
                c[y, x] = drk
    return c


_FX_GEN_FN = {
    "proj_orb":     _gen_proj_orb,
    "slash_wave":   _gen_slash_wave,
    "diag_bolt":    _gen_diag_bolt,
    "ground_sigil": _gen_ground_sigil,
    "sky_pillar":   _gen_sky_pillar,
    "heal_pillar":  _gen_heal_pillar,
    "blink_column": _gen_blink_column,
    "impact_burst": _gen_impact_burst,
    "super_impact": _gen_impact_burst,
}


def generate_fx_sprite(fx_key: str, style: str = "lightning", seed: int = 100) -> np.ndarray:
    """Generate a procedural 4-bit indexed MD FX sprite for `(fx_key, style, seed)`."""
    spec = FX_SPEC_BY_KEY[fx_key]
    st = style if style in FX_STYLE_IDS else "lightning"
    return _FX_GEN_FN[fx_key](spec["w"], spec["h"], st, seed)


def make_shimmer_variant(arr: np.ndarray) -> np.ndarray:
    """Create a lively 2nd animation frame from a custom user-painted FX sprite."""
    out = arr.copy()
    h, w = out.shape
    ys, xs = np.where(out > 0)
    for y, x in zip(ys, xs):
        v = int(out[y, x])
        if (x + y) % 3 == 0:
            if v == C_GLD:
                out[y, x] = C_WHT
            elif v == C_ARC:
                out[y, x] = C_HI
            elif v == C_MID:
                out[y, x] = C_ARC
            elif v == C_ORG:
                out[y, x] = C_GLD
            elif v == C_RED:
                out[y, x] = C_ORG
    return out


def import_png_to_fx_canvas(
    png_bytes: bytes,
    fx_key: str,
    palette_p1: list[list[int]],
    *,
    strip_greenscreen: bool = False,
) -> np.ndarray:
    """Convert any uploaded PNG / green-screen image into an exact `(H, W)` 4-bit indexed FX sprite."""
    assert Image is not None, "Pillow required to import FX PNG"
    spec = FX_SPEC_BY_KEY[fx_key]
    tw, th = spec["w"], spec["h"]
    im = Image.open(io.BytesIO(png_bytes)).convert("RGBA")
    arr_rgba = np.array(im)

    if strip_greenscreen:
        r, g, b, a = arr_rgba[:, :, 0], arr_rgba[:, :, 1], arr_rgba[:, :, 2], arr_rgba[:, :, 3]
        is_green = (g > 150) & (g > r.astype(np.int16) + 55) & (g > b.astype(np.int16) + 55)
        arr_rgba[is_green, 3] = 0
        im = Image.fromarray(arr_rgba)

    # Crop non-transparent bbox
    alpha = arr_rgba[:, :, 3]
    ys, xs = np.where(alpha >= 96)
    if len(ys) == 0:
        return np.zeros((th, tw), dtype=np.uint8)
    crop = im.crop((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))
    cw, ch = crop.size
    scale = min((tw - 2) / max(1, cw), (th - 2) / max(1, ch))
    nw = max(1, min(tw, int(round(cw * scale))))
    nh = max(1, min(th, int(round(ch * scale))))
    resized = crop.resize((nw, nh), Image.Resampling.NEAREST)

    canvas = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    canvas.paste(resized, ((tw - nw) // 2, (th - nh) // 2), resized)
    return rgba_to_indexed_exact_or_nearest(canvas, palette_p1)


def _make_phantom_clone(src_112: np.ndarray, style: str = "lightning", shimmer: int = 0) -> np.ndarray:
    """Turn any character's own 112x112 pose into a crisp, glowing 1:1 energy-phantom clone!"""
    core, hi, mid, edge, drk = _style_colors(style)
    out = np.zeros_like(src_112)
    fg = src_112 > 0
    if not np.any(fg):
        return out
    ys, xs = np.where(fg)
    for y, x in zip(ys, xs):
        v = int(src_112[y, x])
        if v == 1:
            out[y, x] = drk if ((x + y + shimmer) % 2 == 0) else mid
        elif v in (2, 5, 7, 15):
            out[y, x] = core if ((y + shimmer) % 2 == 0) else hi
        else:
            out[y, x] = edge if ((x + y + shimmer) % 2 == 0) else mid
    return out


def _gen_overcharge_quadrant(q_size: int, radius: float, frame: int) -> np.ndarray:
    """Generate the top-left (q_size x q_size) quadrant of a colossal 4-way symmetric Overcharge Spirit Gun sphere.

    Uses authentic 1994 Battle FX CRAM indices [2..5] (zero muddy dark rim) matching Treasure's radiant
    starburst plasma aesthetic: pure blinding white core (2), electric ice-cyan inner glow (5),
    vibrant azure starburst rays (4), and deep spirit-blue outer corona spikes (3)!
    """
    c = np.zeros((q_size, q_size), dtype=np.uint8)
    cx = float(q_size) - 0.5
    cy = float(q_size) - 0.5
    # Frame 0 vs Frame 1 alternates phase & pulse for intense 30Hz arcade energy roar
    pulse = 1.025 if (frame & 1) else 0.975
    eff_r = radius * pulse
    n_rays = 28.0 if q_size <= 40 else (32.0 if q_size <= 48 else 40.0)
    phase = 3.14159 if (frame & 1) else 0.0

    for y in range(q_size):
        dy = cy - y
        for x in range(q_size):
            dx = cx - x
            r = math.hypot(dx, dy)
            ang = math.atan2(dy, dx)
            # Razor-sharp radial starburst rays (matching classic 1994 Spirit Gun silhouette!)
            ray_wave = 0.5 + 0.5 * math.cos(ang * n_rays + phase)
            spike = (ray_wave ** 1.6) * 0.16 + 0.03 * math.sin(ang * (n_rays * 0.5))
            nr = r / (eff_r * (0.86 + spike))
            if nr > 1.00:
                continue
            dith = (x + y + frame) & 1
            if nr <= 0.44:
                c[y, x] = 2  # Pure round blazing white spirit core
            elif nr <= 0.54:
                c[y, x] = 2 if (dith == 0 or ray_wave > 0.65) else 5
            elif nr <= 0.69:
                c[y, x] = 5 if (nr <= 0.62 or dith == 0 or ray_wave > 0.72) else 4
            elif nr <= 0.85:
                c[y, x] = 4 if (nr <= 0.77 or dith == 0 or ray_wave > 0.60) else 3
            else:
                # Outer razor starburst tips in deep spirit blue & sparkling cyan tips
                if ray_wave > 0.78 and nr <= 0.94 and dith == 0:
                    c[y, x] = 4
                else:
                    c[y, x] = 3

    # Subtle bright crackling energy filaments radiating out from the white core into the cyan corona
    arc_r0 = int(radius * 0.36)
    arc_r1 = int(radius * 0.82)
    for k, ang_deg in enumerate((22.0, 62.0) if (frame & 1) == 0 else (34.0, 74.0)):
        rad_a = math.radians(ang_deg)
        x0 = int(round(cx - arc_r0 * math.cos(rad_a)))
        y0 = int(round(cy - arc_r0 * math.sin(rad_a)))
        x1 = int(round(cx - arc_r1 * math.cos(rad_a)))
        y1 = int(round(cy - arc_r1 * math.sin(rad_a)))
        _draw_jagged_line(c, x0, y0, x1, y1, 2 if k == 0 else 5, thickness=1, jitter=1, seed=400 + frame * 17 + k)
    return c


def _pack_symmetric_quadrant_fx(
    quad: np.ndarray,
    cur_tile: int,
    *,
    max_tiles: int = 54,
) -> tuple[bytes, bytes, int]:
    """Pack a top-left (Q x Q) quadrant into a 4-way H/V-mirrored (2Q x 2Q) Treasure Meta-Sprite!

    Reuses the exact same VRAM tiles across all 4 quadrants using Treasure's native Meta-Sprite
    per-piece H-flip (b2 |= 0x10) and V-flip (b2 |= 0x20), rendering up to 128x128 colossal FX
    within <= 54 VRAM tiles (100% hardware-safe on real 1994 Mega Drive VDP)!
    """
    q_size = quad.shape[0]
    assert quad.shape == (q_size, q_size) and q_size % 8 == 0 and q_size <= 64
    q_tiles = q_size // 8
    padded = quad.copy()

    counts = np.zeros((q_tiles, q_tiles), dtype=np.int32)
    for ty in range(q_tiles):
        for tx in range(q_tiles):
            counts[ty, tx] = int((padded[ty * 8 : (ty + 1) * 8, tx * 8 : (tx + 1) * 8] > 0).sum())
    occ = counts > 0
    if int(occ.sum()) > max_tiles:
        occ_coords = [(int(counts[ty, tx]), ty, tx) for ty in range(q_tiles) for tx in range(q_tiles) if occ[ty, tx]]
        occ_coords.sort()
        for _, ty, tx in occ_coords[: len(occ_coords) - max_tiles]:
            occ[ty, tx] = False
            padded[ty * 8 : (ty + 1) * 8, tx * 8 : (tx + 1) * 8] = 0

    # Greedy 4x4 hardware sprite packing inside quadrant
    used = np.zeros_like(occ)
    pieces: list[tuple[int, int, int, int]] = []
    for ty in range(q_tiles):
        for tx in range(q_tiles):
            if not occ[ty, tx] or used[ty, tx]:
                continue
            best = (1, 1)
            best_area = 0
            for ph in range(min(4, q_tiles - ty), 0, -1):
                for pw in range(min(4, q_tiles - tx), 0, -1):
                    if used[ty : ty + ph, tx : tx + pw].any():
                        continue
                    if not occ[ty : ty + ph, tx : tx + pw].all():
                        continue
                    if pw * ph > best_area:
                        best_area = pw * ph
                        best = (pw, ph)
            pw, ph = best
            used[ty : ty + ph, tx : tx + pw] = True
            pieces.append((tx, ty, pw, ph))

    tile_bytes = bytearray()
    all_desc: list[list[int]] = []
    rel = 0
    for tx, ty, pw, ph in pieces:
        blk = padded[ty * 8 : (ty + ph) * 8, tx * 8 : (tx + pw) * 8]
        tile_bytes.extend(encode_col_major_4bpp(blk))
        cx_tl = -q_size + tx * 8 + pw * 4
        cy_tl = -q_size + ty * 8 + ph * 4
        sz_bits = ((pw - 1) << 2) | (ph - 1)
        # Mirror across all 4 quadrants referencing the exact same VRAM tiles!
        for cx, cy, flip_bits in (
            (cx_tl,  cy_tl,  0x00),  # Top-Left
            (-cx_tl, cy_tl,  0x10),  # Top-Right (H-flip)
            (cx_tl,  -cy_tl, 0x20),  # Bottom-Left (V-flip)
            (-cx_tl, -cy_tl, 0x30),  # Bottom-Right (H+V flip)
        ):
            b0 = (cx + 0x40) & 0x7F
            b1 = (cy + 0x40) & 0x7F
            b2 = sz_bits | flip_bits
            all_desc.append([b0, b1, b2, rel & 0xFF])
        rel += pw * ph

    if rel == 0 or not all_desc:
        return b"\x00" * 32, struct.pack(">HH", 0x8000 | (cur_tile & 0x7FFF), 1) + bytes([0xC0, 0x40, 0x00, 0x00]), 1

    all_desc[-1][0] |= 0x80  # End-of-descriptor marker on final piece
    desc_bytes = bytearray()
    for p in all_desc:
        desc_bytes.extend(p)
    header = struct.pack(">HH", 0x8000 | (cur_tile & 0x7FFF), rel)
    return bytes(tile_bytes), header + bytes(desc_bytes), rel


def _spiked_bomb_quadrant() -> np.ndarray:
    # A jagged violet rim and detached sparks surround the opaque black core.
    pixels = (
        "................",
        "...l............",
        "............l...",
        "...........ll...",
        "....l......lwl..",
        ".....lv...lwwl..",
        ".....lvv..lvdl..",
        "......lvvldssl..",
        "......ldddssilll",
        "....llldvsiidsdd",
        "...lwvvdsiiiiiii",
        "..lvvddsiiiiiiii",
        ".llvsiiiiiiiiiii",
        "...llsviiiiiiiii",
        ".....llviiiiiiii",
        "......lviiiisddi",
    )
    colors = {".": 0, "i": 1, "w": 2, "s": 6, "d": 7, "v": 8, "l": 11}
    return np.array([[colors[pixel] for pixel in row] for row in pixels], dtype=np.uint8)


def _dark_bomb_blast(base_tile: int) -> tuple[bytes, list[bytes]]:
    """Build five impact frames from four cloud tiles, one flare, and one ember."""
    y, x = np.indices((16, 16))
    dx, dy = 15.5 - x, 15.5 - y
    radius, angle = np.hypot(dx, dy), np.arctan2(dy, dx)
    edge = 13 + 2.5 * np.cos(angle * 14) + np.sin(angle * 7)
    cloud = np.zeros((16, 16), dtype=np.uint8)
    cloud[radius < edge] = 11
    cloud[radius < edge - 2.5] = 8
    cloud[radius < edge - 4.0] = 7
    cloud[radius < edge - 6.0] = 1
    cloud[(radius < edge) & (radius > edge - 2.5) & (np.cos(angle * 14) > 0.4)] = 2
    cloud[(radius < 10) & (radius > 5) & (np.cos(angle * 19 + radius * 0.5) > 0.84)] = 11
    cloud[4, 5] = 11  # Retain one isolated fleck in each corner.
    cloud_tiles, cloud_meta, count = _pack_symmetric_quadrant_fx(cloud, base_tile)
    assert count == 4
    flare = np.array([
        [0,0,0,0,0,0,11,11], [0,0,0,0,11,11,2,2], [0,0,0,11,2,2,2,11],
        [0,0,11,2,2,11,11,8], [0,11,2,2,11,8,7,11], [0,11,2,11,8,7,11,2],
        [11,2,2,11,7,11,2,2], [11,2,11,8,11,2,2,11],
    ], dtype=np.uint8)
    ember = np.array([
        [0,0,0,0,0,0,0,2], [0,0,0,0,0,0,11,0], [0,0,0,0,0,11,8,0],
        [0,0,0,0,11,8,0,0], [0,0,0,11,7,0,0,0], [0,0,11,8,0,0,0,0],
        [0,11,7,0,0,0,0,0], [8,0,0,0,0,0,0,0],
    ], dtype=np.uint8)
    tiles = cloud_tiles + encode_col_major_4bpp(flare) + encode_col_major_4bpp(ember)
    cloud_pieces = [(bx & 0x7f, by, size, tile)
                    for bx, by, size, tile in struct.iter_unpack("BBBB", cloud_meta[4:])]

    def meta(*, dense=False, flares=(), embers=()):
        pieces = list(cloud_pieces) if dense else []
        for cx, cy in flares:
            pieces.extend((64 + cx + x, 64 + cy + y, flip, 4) for x, y, flip in
                          ((-4,-4,0), (4,-4,0x10), (-4,4,0x20), (4,4,0x30)))
        pieces.extend((64 + x, 64 + y, flip, 5) for x, y, flip in embers)
        desc = bytearray(struct.pack(">HH", 0x8000 | base_tile, 6))
        for piece in pieces:
            desc.extend(piece)
        desc[-4] |= 0x80
        return bytes(desc)

    return tiles, [
        meta(flares=((0,0),), embers=((-12,-6,0x10),(13,7,0x20),(8,-12,0),(-5,11,0x30))),
        meta(dense=True, flares=((-13,9),(8,-14)), embers=((18,-10,0),(17,13,0x20))),
        meta(dense=True, flares=((-21,3),(4,-20),(20,12)), embers=((-15,20,0x30),(26,-7,0))),
        meta(flares=((-22,-8),(15,15)), embers=((10,-22,0),(26,-13,0),(-10,23,0x30),(-31,9,0x30))),
        meta(embers=((-29,-14,0x10),(-12,26,0x30),(12,-28,0),(28,18,0x20),(34,-5,0))),
    ]


def _pack_fx_h_mirror(arr: np.ndarray, cur_tile: int, cx_off: int = 0, cy_off: int = 0) -> tuple[bytes, bytes, int]:
    """Pack ONLY the left half of a horizontally symmetric FX sprite and mirror the right half via MD VDP H-flip
    (cuts VRAM tile footprint in half!)."""
    h, w = arr.shape
    half_w = (w // 2) // 8 * 8
    if half_w < 8 or (w % 16 != 0):
        return _pack_fx_rect(arr, cur_tile, cx_off=cx_off, cy_off=cy_off)
    left = arr[:, :half_w]
    tw, th = half_w // 8, h // 8
    tile_bytes = bytearray()
    pieces: list[tuple[int, int, int, int, int]] = []
    rel = 0
    for tx in range(0, tw, 4):
        pw = min(4, tw - tx)
        for ty in range(0, th, 4):
            ph = min(4, th - ty)
            blk = left[ty * 8 : (ty + ph) * 8, tx * 8 : (tx + pw) * 8]
            if not np.any(blk > 0):
                continue
            tile_bytes.extend(encode_col_major_4bpp(blk))
            pieces.append((tx, ty, pw, ph, rel))
            rel += pw * ph
    if rel == 0 or not pieces:
        return b"\x00" * 32, struct.pack(">HH", 0x8000 | (cur_tile & 0x7FFF), 1) + bytes([0xC0, 0x40, 0x00, 0x00]), 1
    all_desc: list[list[int]] = []
    for tx, ty, pw, ph, r_idx in pieces:
        px_l = (tx * 8 + pw * 4) - (w // 2) + cx_off
        px_r = -(px_l - cx_off) + cx_off
        py_c = (ty * 8 + ph * 4) - (h // 2) + 0x40 + cy_off
        b2_base = ((pw - 1) << 2) | (ph - 1)
        all_desc.append([(px_l + 0x40) & 0x7F, max(0, min(255, py_c)), b2_base, r_idx & 0xFF])
        all_desc.append([(px_r + 0x40) & 0x7F, max(0, min(255, py_c)), b2_base | 0x40, r_idx & 0xFF])
    all_desc[-1][0] |= 0x80
    desc_bytes = bytearray()
    for p in all_desc:
        desc_bytes.extend(p)
    header = struct.pack(">HH", 0x8000 | (cur_tile & 0x7FFF), rel)
    return bytes(tile_bytes), header + bytes(desc_bytes), rel


def _pack_fx_rect(arr: np.ndarray, cur_tile: int, cx_off: int = 0, cy_off: int = 0) -> tuple[bytes, bytes, int]:
    """Pack an arbitrary (H, W) multiple-of-8 FX sprite into Treasure Meta-Sprite descriptor + 4bpp tiles."""
    h, w = arr.shape
    tw, th = w // 8, h // 8
    tile_bytes = bytearray()
    desc_pieces = bytearray()
    pieces: list[tuple[int, int, int, int]] = []
    for tx in range(0, tw, 4):
        pw = min(4, tw - tx)
        for ty in range(0, th, 4):
            ph = min(4, th - ty)
            pieces.append((tx, ty, pw, ph))

    rel_tile = 0
    for idx_p, (tx, ty, pw, ph) in enumerate(pieces):
        blk = arr[ty * 8 : (ty + ph) * 8, tx * 8 : (tx + pw) * 8]
        tile_bytes.extend(encode_col_major_4bpp(blk))
        px_center = (tx * 8 + pw * 4) - (w // 2) + cx_off
        py_center = (ty * 8 + ph * 4) - (h // 2) + 0x40 + cy_off
        is_last = 0x80 if idx_p == len(pieces) - 1 else 0x00
        b0 = is_last | ((px_center + 0x40) & 0x7F)
        b1 = max(0, min(255, py_center))
        b2 = ((pw - 1) << 2) | (ph - 1)
        b3 = rel_tile & 0xFF
        desc_pieces.extend([b0, b1, b2, b3])
        rel_tile += pw * ph

    header = struct.pack(">HH", 0x8000 | (cur_tile & 0x7FFF), rel_tile)
    return bytes(tile_bytes), header + bytes(desc_pieces), rel_tile


def _pack_clone_fx(arr: np.ndarray, cur_tile: int, max_tiles: int = 44, anchor_cx: int = 56, anchor_cy: int = 64) -> tuple[bytes, bytes, int]:
    """Pack a 112x112 character pose as a 1:1 FX Meta-Sprite clone (strictly <= 44 tiles, floor-aligned)."""
    ys, xs = np.where(arr > 0)
    if len(ys) == 0:
        return b"\x00" * 32, struct.pack(">HH", 0x8000 | (cur_tile & 0x7FFF), 1) + bytes([0xC0, 0x40, 0x00, 0x00]), 1
    x0 = (int(xs.min()) // 8) * 8
    y0 = (int(ys.min()) // 8) * 8
    x1 = ((int(xs.max()) // 8) + 1) * 8
    y1 = ((int(ys.max()) // 8) + 1) * 8
    padded = arr[y0:y1, x0:x1].copy()
    th_all, tw_all = padded.shape[0] // 8, padded.shape[1] // 8

    counts = np.zeros((th_all, tw_all), dtype=np.int32)
    for ty in range(th_all):
        for tx in range(tw_all):
            counts[ty, tx] = int((padded[ty * 8 : (ty + 1) * 8, tx * 8 : (tx + 1) * 8] > 0).sum())
    occ = counts > 0
    if int(occ.sum()) > max_tiles:
        occ_coords = [(int(counts[ty, tx]), ty, tx) for ty in range(th_all) for tx in range(tw_all) if occ[ty, tx]]
        occ_coords.sort()
        for _, ty, tx in occ_coords[: len(occ_coords) - max_tiles]:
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
                    if not occ[ty : ty + ph, tx : tx + pw].all():
                        continue
                    if pw * ph > best_area:
                        best_area = pw * ph
                        best = (pw, ph)
            pw, ph = best
            used[ty : ty + ph, tx : tx + pw] = True
            pieces.append((tx, ty, pw, ph))

    tile_bytes = bytearray()
    desc_pieces = bytearray()
    rel = 0
    for idx_p, (tx, ty, pw, ph) in enumerate(pieces):
        blk = padded[ty * 8 : (ty + ph) * 8, tx * 8 : (tx + pw) * 8]
        tile_bytes.extend(encode_col_major_4bpp(blk))
        px_c = (x0 + tx * 8 + pw * 4) - anchor_cx
        py_c = (y0 + ty * 8 + ph * 4) - anchor_cy
        b0 = ((px_c + 0x40) & 0x7F) | (0x80 if idx_p == len(pieces) - 1 else 0x00)
        b1 = (py_c + 0x40) & 0xFF
        b2 = ((pw - 1) << 2) | (ph - 1)
        desc_pieces.extend(bytes([b0, b1, b2, rel & 0xFF]))
        rel += pw * ph

    header = struct.pack(">HH", 0x8000 | (cur_tile & 0x7FFF), rel)
    return bytes(tile_bytes), header + bytes(desc_pieces), rel


def _build_fx_attack_box_bytes(
    fx_key: str,
    damage: int,
    hit_effect: str = "heavy",
    box_scale: str = "normal",
) -> bytes:
    """Build a 12-byte bit7-terminated Treasure Flag 0x60 FX attack+guard hitbox payload."""
    spec = FX_SPEC_BY_KEY.get(fx_key, FX_SPEC_BY_KEY["proj_orb"])
    he = HIT_EFFECT_PRESETS.get(hit_effect, HIT_EFFECT_PRESETS["heavy"])
    mult = BOX_SCALE_MULT.get(box_scale, 1.0)

    dmg = max(1, min(120, int(damage)))
    chip_stun = max(2, min(32, int(round(dmg * float(he["stun_mult"])))))
    hit_prop = int(he["hit_prop"]) & 0xFF
    hit_flag = int(he["hit_flag"]) & 0xFF

    hw = max(6, min(48, int(round(spec["base_hw"] * mult))))
    hh = max(6, min(48, int(round(spec["base_hh"] * mult))))
    ghw = max(8, min(52, hw + 4))
    ghh = max(8, min(52, hh + 4))

    # Standard centered FX box: cx=0x7F/0x80, cy=0x7F
    return bytes([
        dmg, chip_stun, hit_prop, hit_flag,
        0x80 | hw, 0x80, hh, 0x7F,
        0x80 | ghw, 0x80, ghh, 0x7F,
    ])


def build_character_fx_tables_and_bank(
    orig_rom: bytes,
    char_frames: dict[str, np.ndarray],
    skills: dict[str, Any] | None = None,
    *,
    fx_config: dict[str, Any] | None = None,
    custom_fx_frames: dict[str, np.ndarray] | None = None,
) -> dict[str, Any]:
    """Build 64KB FX+Clone Tile Bank & relocated Meta/Anim/Hitbox tables with 8 custom FX + 7 per-skill hitboxes!"""
    from .m68k_parametric import SKILL_ORDER, normalize_skills_commands
    from .skill_forge import uses_body_bombs, uses_bomb_orbits, uses_bomb_wave

    cfg = normalize_skills_commands(skills)
    body_bombs = uses_body_bombs(cfg) or uses_bomb_wave(cfg)
    bomb_orbits = uses_bomb_orbits(cfg)
    layered_orbits = uses_bomb_orbits(cfg, style="spiked_depth")
    spiked_orbits = layered_orbits or uses_bomb_orbits(cfg, style="spiked")
    dark_blast = uses_bomb_orbits(cfg, impact_style="dark_blast")
    orbit_steps = BODY_BOMB_SPIKED_STEPS if spiked_orbits else BODY_BOMB_ORBIT_STEPS
    orbit_slots = orbit_steps if layered_orbits else 2 * orbit_steps
    impact_slots = len(BODY_BOMB_BLAST_TICKS) if dark_blast else 1 + int(spiked_orbits)
    fxc = normalize_fx_config(fx_config)
    custom_fx = custom_fx_frames or {}

    # 1. Verified Treasure Japan/Brazil ROM shared FX table addresses (0x0D8F1A..0x0DA000)
    orig_fx_bank_base = 0x00240000
    orig_fx_meta_base = 0x000D8F1A
    orig_fx_meta_end = 0x000D92CA
    orig_fx_anim_base = 0x000D92CA
    orig_fx_anim_end = 0x000D9A3A
    orig_fx_hbox_base = 0x000D9A3A
    orig_fx_hbox_end = 0x000DA000

    # Copy original FX tile bank (first 32 KB = 1024 tiles); custom FX + clones live in tiles 1024..2047
    fx_bank = bytearray(65536)
    fx_bank[:32768] = orig_rom[orig_fx_bank_base : orig_fx_bank_base + 32768]
    cur_tile = 1024

    fallback_pose = next(iter(char_frames.values())) if char_frames else np.zeros((CANVAS_H, CANVAS_W), dtype=np.uint8)

    def _pick(*keys: str) -> np.ndarray:
        for k in keys:
            if k in char_frames and char_frames[k] is not None:
                return char_frames[k]
        return fallback_pose

    gath_src = _pick("proj_gather", "raikou_gather", "clone_cast_1", "idle_1")
    fire_src = _pick("proj_fire", "raikou_fire", "clone_cast_2", "jab_active")
    dash_src = _pick("dash_lean", "combo_lunge", "walk_1")

    # 2. Build 22 custom FX & 1:1 Clone meta-sprite slots (slots 60..81) + 6 Overcharge Giant Spirit Gun slots (82..87)
    orig_n_ms = struct.unpack_from(">H", orig_rom, orig_fx_meta_base)[0] // 2  # 60
    assert orig_n_ms == 60, f"Unexpected original FX meta-sprite count at 0x{orig_fx_meta_base:06X}: {orig_n_ms}"
    extra_ms = 30 + (orbit_slots + impact_slots if bomb_orbits else 0)
    new_n_ms = orig_n_ms + extra_ms
    delta_ms = extra_ms * 2
    ms_ptrs = bytearray(new_n_ms * 2)
    for i in range(orig_n_ms):
        old_off = struct.unpack_from(">H", orig_rom, orig_fx_meta_base + i * 2)[0]
        assert (old_off & 1) == 0, f"Odd original FX meta ptr at slot {i}: 0x{old_off:04X}"
        struct.pack_into(">H", ms_ptrs, i * 2, old_off + delta_ms)
    ms_body = bytearray(orig_rom[orig_fx_meta_base + orig_n_ms * 2 : orig_fx_meta_end])

    def add_fx_slot(slot_id: int, t_bytes: bytes, d_bytes: bytes, n_tiles: int) -> None:
        nonlocal cur_tile
        if cur_tile + n_tiles > 2048:
            raise ValueError(f"FX tile bank overflow at slot {slot_id}: {cur_tile + n_tiles} > 2048")
        fx_bank[cur_tile * 32 : (cur_tile + n_tiles) * 32] = t_bytes
        off = new_n_ms * 2 + len(ms_body)
        assert (off & 1) == 0, f"Odd FX meta descriptor offset for slot {slot_id}: 0x{off:04X}"
        struct.pack_into(">H", ms_ptrs, slot_id * 2, off)
        ms_body.extend(d_bytes)
        cur_tile += n_tiles

    g_style = fxc["global_style"]

    def add_clone_pair(slot_a: int, slot_b: int, src: np.ndarray) -> None:
        for sid, sh in ((slot_a, 0), (slot_b, 1)):
            cl = _make_phantom_clone(src, style=g_style, shimmer=sh)
            tb, db, nt = _pack_clone_fx(cl, cur_tile, max_tiles=44, anchor_cx=56, anchor_cy=64)
            add_fx_slot(sid, tb, db, nt)

    add_clone_pair(60, 61, gath_src)
    add_clone_pair(70, 71, fire_src)
    add_clone_pair(72, 73, dash_src)

    # Pack all 8 customizable FX visual sprites (custom uploaded/painted pixels OR styled procedural art!)
    for idx_fx, spec in enumerate(FX_SPRITE_SPECS):
        fkey = spec["key"]
        w, h = spec["w"], spec["h"]
        st = fxc["slot_styles"].get(fkey, g_style)
        if fkey in custom_fx and custom_fx[fkey] is not None and custom_fx[fkey].shape == (h, w):
            arr_a = custom_fx[fkey].astype(np.uint8)
            arr_b = make_shimmer_variant(arr_a)
        else:
            base_seed = (idx_fx + 1) * 100
            arr_a = generate_fx_sprite(fkey, st, seed=base_seed)
            arr_b = generate_fx_sprite(fkey, st, seed=base_seed + 5)
        sym_mode = fxc.get("slot_symmetry", {}).get(fkey, "none")
        for sid, arr in ((spec["ms_a"], arr_a), (spec["ms_b"], arr_b)):
            if sym_mode == "hv_quad" and (arr.shape[0] == arr.shape[1]) and (arr.shape[0] % 16 == 0):
                q = arr.shape[0] // 2
                tb, db, nt = _pack_symmetric_quadrant_fx(arr[:q, :q], cur_tile, max_tiles=52)
            elif sym_mode == "h_mirror":
                tb, db, nt = _pack_fx_h_mirror(arr, cur_tile, cx_off=0, cy_off=spec["cy_off"])
            else:
                tb, db, nt = _pack_fx_rect(arr, cur_tile, cx_off=0, cy_off=spec["cy_off"])
            add_fx_slot(sid, tb, db, nt)

    # Pack 3 colossal 4-quadrant mirrored Overcharge Giant Spirit Gun tiers (slots 82..87):
    #   Lv9 = 80x80 (q=40, r=37.5), Lv10 = 96x96 (q=48, r=45.5), Lv11 MAX = 128x128 (q=64, r=59.5 -> 120px blazing sun!)
    overcharge_tiers = (
        (82, 83, 40, 37.5, 24),
        (84, 85, 48, 45.5, 34),
        (86, 87, 64, 59.5, 52),
    )
    for ms_a, ms_b, q_sz, rad, max_t in overcharge_tiers:
        for fr_i, sid in ((0, ms_a), (1, ms_b)):
            quad = _gen_overcharge_quadrant(q_sz, rad, fr_i)
            tb, db, nt = _pack_symmetric_quadrant_fx(quad, cur_tile, max_tiles=max_t)
            add_fx_slot(sid, tb, db, nt)

    if bomb_orbits:
        if spiked_orbits:
            quadrant = _spiked_bomb_quadrant()
            if layered_orbits:
                # Keep the same black core and spike silhouette, inset by two pixels per side.
                sample = (np.arange(14) * 16 + 8) // 14
                quadrant = np.pad(quadrant[np.ix_(sample, sample)], ((2, 0), (2, 0)))
            bomb_tiles, bomb_desc, bomb_tile_count = _pack_symmetric_quadrant_fx(quadrant, cur_tile)
            assert bomb_tile_count == BODY_BOMB_SPIKED_TILES
            radius_x, radius_y = (30, 16) if layered_orbits else (33, 17)
        else:
            bomb = np.array([
                [0,0,0,0,8,2,0,0],
                [0,0,8,11,8,0,0,0],
                [0,8,11,6,7,11,0,0],
                [8,11,1,1,1,6,8,0],
                [8,7,1,1,1,1,8,0],
                [8,7,1,1,1,6,8,0],
                [0,8,7,6,7,8,0,0],
                [0,0,8,11,8,0,0,0],
            ],dtype=np.uint8)
            bomb_tiles, bomb_desc, bomb_tile_count = _pack_fx_rect(bomb, cur_tile)
            radius_x, radius_y = 25, 11
        for count in ((1,) if layered_orbits else (2, 1)):
            for phase in range(orbit_steps):
                offset = phase if layered_orbits else (2 - count) * orbit_steps + phase
                if spiked_orbits and count == 2 and phase >= orbit_steps // 2:
                    # Identical bombs trade places after half a turn. Reuse the descriptor.
                    slot = BODY_BOMB_ORBIT_META + offset
                    previous_slot = slot - orbit_steps // 2
                    ms_ptrs[slot*2:slot*2+2] = ms_ptrs[previous_slot*2:previous_slot*2+2]
                    continue
                desc = bytearray(bomb_desc[:4])
                for idx in range(count):
                    theta = phase * 2 * math.pi / orbit_steps + idx * math.pi
                    dx, dy = round(radius_x * math.cos(theta)), round(radius_y * math.sin(theta))
                    for i in range(4, len(bomb_desc), 4):
                        bx, by, size_flip, tile = bomb_desc[i:i+4]
                        desc.extend(((bx & 0x7F) + dx, by + dy, size_flip, tile))
                desc[-4] |= 0x80
                add_fx_slot(BODY_BOMB_ORBIT_META + offset, bomb_tiles if offset == 0 else b"",
                            bytes(desc), bomb_tile_count if offset == 0 else 0)
        impact_meta = BODY_BOMB_ORBIT_META + orbit_slots
        if dark_blast:
            tiles, frames = _dark_bomb_blast(cur_tile)
            assert len(frames) == impact_slots
            for i, desc in enumerate(frames):
                add_fx_slot(impact_meta + i, tiles if i == 0 else b"", desc, len(tiles) // 32 if i == 0 else 0)
        else:
            impact = custom_fx.get("impact_burst")
            if impact is None:
                impact = generate_fx_sprite("impact_burst", g_style, seed=710)
            if spiked_orbits:
                tb, db, nt = _pack_symmetric_quadrant_fx(impact[:16, :16], cur_tile)
                add_fx_slot(impact_meta, tb, db, nt)
                # A second frame reuses the impact tiles as the four quadrants fly apart.
                spread = bytearray(db)
                for i in range(4, len(spread), 4):
                    spread[i] += -4 if (spread[i] & 0x7F) < 64 else 4
                    spread[i+1] += -4 if spread[i+1] < 64 else 4
                add_fx_slot(impact_meta + 1, b"", bytes(spread), 0)
            else:
                sample = np.arange(24) * 32 // 24
                tb, db, nt = _pack_fx_rect(impact[np.ix_(sample, sample)], cur_tile)
                add_fx_slot(impact_meta, tb, db, nt)

    fx_meta_bytes = bytes(ms_ptrs) + bytes(ms_body)
    assert len(fx_meta_bytes) <= 0x1000, f"FX Meta table overflow: {len(fx_meta_bytes)}B"

    # 3. Build Extended FX Hitbox Table @ 0x002C4000:
    #    orig 85 + 22 base FX + 14 per-skill + 12 Overcharge + 4 super frames.
    first_hb_data = struct.unpack_from(">H", orig_rom, orig_fx_hbox_base + 2)[0]
    orig_n_hb = first_hb_data // 4  # 85
    extra_hb = 22 + 14 + 12 + 6 + (2 if body_bombs else 0)
    new_n_hb = orig_n_hb + extra_hb
    delta_hb = extra_hb * 4
    hb_hdr = bytearray(new_n_hb * 4)
    for i in range(orig_n_hb):
        flg, sl, off = struct.unpack_from(">BBH", orig_rom, orig_fx_hbox_base + i * 4)
        struct.pack_into(">BBH", hb_hdr, i * 4, flg, sl, off + delta_hb)
    hb_data = bytearray(orig_rom[orig_fx_hbox_base + first_hb_data : orig_fx_hbox_end])
    zero_hb_off = new_n_hb * 4

    def add_hb(hb_idx: int, flg: int, meta_slot: int, box_bytes: bytes | None) -> None:
        if box_bytes is None:
            off = zero_hb_off
        else:
            off = new_n_hb * 4 + len(hb_data)
            hb_data.extend(box_bytes)
        struct.pack_into(">BBH", hb_hdr, hb_idx * 4, flg, meta_slot, off)

    # Legacy/shared FX hitboxes (slots H+0..H+21)
    pillar_box = _build_fx_attack_box_bytes("sky_pillar", cfg["sky_strike"].get("damage", 18), cfg["sky_strike"].get("hit_effect", "knockdown"), cfg["sky_strike"].get("box_scale", "normal"))
    diag_box   = _build_fx_attack_box_bytes("diag_bolt",  cfg["air_barrage"].get("damage", 12), cfg["air_barrage"].get("hit_effect", "heavy"), cfg["air_barrage"].get("box_scale", "normal"))
    heal_box   = _build_fx_attack_box_bytes("heal_pillar", cfg["fusion_heal"].get("damage", 10), cfg["fusion_heal"].get("hit_effect", "knockdown"), cfg["fusion_heal"].get("box_scale", "normal"))
    claw_box   = _build_fx_attack_box_bytes("slash_wave", cfg["rush_combo"].get("damage", 6), cfg["rush_combo"].get("hit_effect", "light"), cfg["rush_combo"].get("box_scale", "normal"))

    H = orig_n_hb
    HB_CLONE_GATH_A = H + 0;  add_hb(HB_CLONE_GATH_A, 0x00, 60, None)
    HB_CLONE_GATH_B = H + 1;  add_hb(HB_CLONE_GATH_B, 0x00, 61, None)
    HB_SIGIL_A      = H + 2;  add_hb(HB_SIGIL_A,      0x00, 62, None)
    HB_SIGIL_B      = H + 3;  add_hb(HB_SIGIL_B,      0x00, 63, None)
    HB_PILLAR_A     = H + 4;  add_hb(HB_PILLAR_A,     0x60, 64, pillar_box)
    HB_PILLAR_B     = H + 5;  add_hb(HB_PILLAR_B,     0x00, 65, None)
    HB_DIAG_A       = H + 6;  add_hb(HB_DIAG_A,       0x60, 66, diag_box)
    HB_DIAG_B       = H + 7;  add_hb(HB_DIAG_B,       0x60, 67, diag_box)
    HB_HEAL_A       = H + 8;  add_hb(HB_HEAL_A,       0x60, 68, heal_box)
    HB_HEAL_B       = H + 9;  add_hb(HB_HEAL_B,       0x00, 69, None)
    HB_CLONE_FIRE_A = H + 10; add_hb(HB_CLONE_FIRE_A, 0x00, 70, None)
    HB_CLONE_FIRE_B = H + 11; add_hb(HB_CLONE_FIRE_B, 0x00, 71, None)
    HB_CLONE_DASH_A = H + 12; add_hb(HB_CLONE_DASH_A, 0x00, 72, None)
    HB_CLONE_DASH_B = H + 13; add_hb(HB_CLONE_DASH_B, 0x00, 73, None)
    HB_CLAW_A       = H + 14; add_hb(HB_CLAW_A,       0x60, 74, claw_box)
    HB_CLAW_B       = H + 15; add_hb(HB_CLAW_B,       0x00, 75, None)
    HB_BLINK_A      = H + 16; add_hb(HB_BLINK_A,      0x00, 76, None)
    HB_BLINK_B      = H + 17; add_hb(HB_BLINK_B,      0x00, 77, None)
    HB_BURST_A      = H + 18; add_hb(HB_BURST_A,      0x00, 78, None)
    HB_BURST_B      = H + 19; add_hb(HB_BURST_B,      0x00, 79, None)
    HB_PILLAR_VIS_A = H + 20; add_hb(HB_PILLAR_VIS_A, 0x00, 64, None)
    HB_PILLAR_VIS_B = H + 21; add_hb(HB_PILLAR_VIS_B, 0x00, 65, None)

    # 7 independent per-skill dynamic FX hitboxes (slots H+22 .. H+35)
    skill_hb_pairs: list[tuple[int, int, str, str]] = []
    for idx_s, sk_key in enumerate(SKILL_ORDER):
        sk = cfg[sk_key]
        fx_key = sk.get("fx_sprite", "proj_orb")
        if fx_key not in FX_SPEC_BY_KEY:
            fx_key = "proj_orb"
        spec = FX_SPEC_BY_KEY[fx_key]
        beh = sk.get("behavior", "projectile_beam")
        dmg = int(sk.get("damage", 12))
        heff = str(sk.get("hit_effect", "heavy"))
        bscale = str(sk.get("box_scale", "normal"))
        box_b = _build_fx_attack_box_bytes(fx_key, dmg, heff, bscale)

        hb_a = H + 22 + idx_s * 2
        hb_b = H + 22 + idx_s * 2 + 1
        # Flying projectiles keep hitbox active on both shimmer frames (A & B);
        # Pillars/bursts pulse on frame A and cool on frame B for crisp multi-hit!
        b_active = beh in ("projectile_beam", "air_volley", "blink_assault", "super_barrage")
        add_hb(hb_a, 0x60 if dmg > 0 else 0x00, spec["ms_a"], box_b if dmg > 0 else None)
        add_hb(hb_b, 0x60 if (dmg > 0 and b_active) else 0x00, spec["ms_b"], box_b if (dmg > 0 and b_active) else None)
        skill_hb_pairs.append((hb_a, hb_b, fx_key, beh))

    # Overcharge Giant Spirit Gun hitboxes (H+36..H+47):
    #   hit_prop = 0x3E (bit 5 = zero hitstop for smooth grinding, bit 4 = chip damage, bits 2..3 = high+low guard, bits 0..1 = heavy)
    #   hit_flag = 0x15 (knockdown blowback on unblocked clean hit)
    ov_base_hb = H + 36
    ov_hb_specs = (
        (82, 83, 16, 12, 36, 36, 40, 40),  # Lv9  (80x80):  chip = 5 / hit
        (84, 85, 20, 14, 44, 44, 48, 48),  # Lv10 (96x96):  chip = 6 / hit
        (86, 87, 24, 16, 56, 56, 60, 60),  # Lv11 (128x128): chip = 7 / hit
    )
    ov_atk_hbs: list[tuple[int, int]] = []
    ov_chg_hbs: list[tuple[int, int]] = []
    for ti, (msa, msb, dmg, stun, hw, hh, ghw, ghh) in enumerate(ov_hb_specs):
        box_ov = bytes([
            dmg, stun, 0x3E, 0x15,
            0x80 | hw, 0x80, hh, 0x7F,
            0x80 | ghw, 0x80, ghh, 0x7F,
        ])
        ha = ov_base_hb + ti * 2
        hb = ov_base_hb + ti * 2 + 1
        add_hb(ha, 0x60, msa, box_ov)
        add_hb(hb, 0x60, msb, box_ov)
        ov_atk_hbs.append((ha, hb))
        ca = ov_base_hb + 6 + ti * 2
        cb = ov_base_hb + 6 + ti * 2 + 1
        add_hb(ca, 0x00, msa, None)
        add_hb(cb, 0x00, msb, None)
        ov_chg_hbs.append((ca, cb))

    super_a, super_b = H + 48, H + 49
    super_cfg = cfg["super_storm"]
    super_fx = FX_SPEC_BY_KEY[super_cfg["fx_sprite"]]
    impact_fx = FX_SPEC_BY_KEY["super_impact"]
    super_box = _build_fx_attack_box_bytes(impact_fx["key"], super_cfg["damage"], "knockdown",
                                         super_cfg["box_scale"])
    add_hb(super_a, 0x60, impact_fx["ms_a"], super_box)
    add_hb(super_b, 0x60, impact_fx["ms_b"], super_box)
    visual_a, visual_b = H + 50, H + 51
    add_hb(visual_a, 0x00, super_fx["ms_a"], None)
    add_hb(visual_b, 0x00, super_fx["ms_b"], None)
    impact_a, impact_b = H + 52, H + 53
    add_hb(impact_a, 0x00, impact_fx["ms_a"], None)
    add_hb(impact_b, 0x00, impact_fx["ms_b"], None)
    if body_bombs:
        bombs_a, bombs_b = H + 54, H + 55
        add_hb(bombs_a, 0x00, FX_SPEC_BY_KEY["heal_pillar"]["ms_a"], None)
        add_hb(bombs_b, 0x00, FX_SPEC_BY_KEY["heal_pillar"]["ms_b"], None)

    fx_hbox_bytes = bytes(hb_hdr) + bytes(hb_data)
    assert len(fx_hbox_bytes) <= 0x1000, f"FX Hitbox table overflow: {len(fx_hbox_bytes)}B"

    # 4. Build extended FX anim table (base, per-skill, Overcharge, super finisher).
    orig_n_an = struct.unpack_from(">H", orig_rom, orig_fx_anim_base)[0] // 2  # 72
    extra_an = 10 + 7 + 6 + 3 + int(body_bombs)
    new_n_an = orig_n_an + extra_an
    delta_an = extra_an * 2
    an_ptrs = bytearray(new_n_an * 2)
    for i in range(orig_n_an):
        old_off = struct.unpack_from(">H", orig_rom, orig_fx_anim_base + i * 2)[0]
        struct.pack_into(">H", an_ptrs, i * 2, old_off + delta_an)
    an_body = bytearray(orig_rom[orig_fx_anim_base + orig_n_an * 2 : orig_fx_anim_end])

    def add_fx_anim(anim_id: int, frames: list[tuple[int, int, int, int, int]]) -> None:
        off = new_n_an * 2 + len(an_body)
        struct.pack_into(">H", an_ptrs, anim_id * 2, off)
        for dur, hb_idx, flags, dx, dy in frames:
            an_body.extend(bytes([dur, hb_idx, flags, 0x00, 0x00, 0x00, (0x80 + dx) & 0xFF, (0x80 + dy) & 0xFF]))

    add_fx_anim(FX_ANIM_SIGIL, [(2, HB_SIGIL_A, 0, 0, 0), (2, HB_SIGIL_B, 0, 0, 0), (2, HB_SIGIL_A, 0, 0, 0), (2, HB_SIGIL_B, 0, 0, 0), (2, HB_SIGIL_A, 0, 0, 0), (2, HB_SIGIL_B, 0x80, 0, 0)])
    add_fx_anim(FX_ANIM_PILLAR, [(3, HB_PILLAR_A, 0, 0, -24), (3, HB_PILLAR_B, 0, 0, -24), (3, HB_PILLAR_A, 0, 0, -24), (3, HB_PILLAR_B, 0, 0, -24), (3, HB_PILLAR_B, 0x80, 0, -24)])
    add_fx_anim(FX_ANIM_DIAG, [(2, HB_DIAG_A, 0, 0, 0), (2, HB_DIAG_B, 0, 0, 0), (2, HB_DIAG_A, 0, 0, 0), (2, HB_DIAG_B, 0, 0, 0), (2, HB_DIAG_A, 0, 0, 0), (2, HB_DIAG_B, 0, 0, 0), (2, HB_DIAG_A, 0, 0, 0), (2, HB_DIAG_B, 0x80, 0, 0)])
    add_fx_anim(FX_ANIM_CLONE_CAST, [(2, HB_CLONE_GATH_B, 0, 0, 0), (2, HB_CLONE_GATH_A, 0, 0, 0), (2, HB_CLONE_GATH_B, 0, 0, 0), (2, HB_CLONE_FIRE_A, 0, 0, 0), (2, HB_CLONE_FIRE_B, 0, 0, 0), (2, HB_CLONE_FIRE_A, 0, 0, 0), (2, HB_CLONE_FIRE_B, 0x80, 0, 0)])
    add_fx_anim(FX_ANIM_HEAL_PILLAR, [(3, HB_HEAL_A, 0, 0, -6), (3, HB_HEAL_B, 0, 0, -8), (3, HB_HEAL_A, 0, 0, -10), (3, HB_HEAL_B, 0, 0, -12), (3, HB_HEAL_B, 0x80, 0, -14)])
    add_fx_anim(FX_ANIM_CLONE_DASH, [(2, HB_CLONE_DASH_B, 0, 0, 0), (2, HB_CLONE_DASH_A, 0, 0, 0), (2, HB_CLONE_DASH_B, 0, 0, 0), (2, HB_CLONE_DASH_A, 0, 0, 0), (2, HB_CLONE_DASH_B, 0, 0, 0), (2, HB_CLONE_DASH_A, 0x80, 0, 0)])
    add_fx_anim(FX_ANIM_CLAW_WAVE, [(2, HB_CLAW_A, 0, 0, 0), (2, HB_CLAW_B, 0, 0, 0), (2, HB_CLAW_A, 0, 0, 0), (2, HB_CLAW_B, 0x80, 0, 0)])
    add_fx_anim(FX_ANIM_BLINK_BOLT, [(2, HB_BLINK_A, 0, 0, -8), (2, HB_BLINK_B, 0, 0, -8), (2, HB_BLINK_A, 0, 0, -8), (2, HB_BLINK_B, 0x80, 0, -8)])
    add_fx_anim(FX_ANIM_IMPACT_BURST, [(2, HB_BURST_A, 0, 0, 0), (2, HB_BURST_B, 0, 0, 0), (2, HB_BURST_A, 0, 0, 0), (2, HB_BURST_B, 0x80, 0, 0)])
    add_fx_anim(FX_ANIM_PILLAR_VIS, [(3, HB_PILLAR_VIS_A, 0, 0, -24), (3, HB_PILLAR_VIS_B, 0, 0, -24), (3, HB_PILLAR_VIS_A, 0, 0, -24), (3, HB_PILLAR_VIS_B, 0, 0, -24), (3, HB_PILLAR_VIS_B, 0x80, 0, -24)])

    # 7 per-skill dynamic FX animations (FX_ANIM_SKILL_BASE + 0..6 = 82..88)
    for idx_s, (hb_a, hb_b, fx_key, beh) in enumerate(skill_hb_pairs):
        aid = FX_ANIM_SKILL_BASE + idx_s
        if beh == "sky_pillar":
            dy = -24 if fx_key in ("sky_pillar", "blink_column") else -12
            add_fx_anim(aid, [(3, hb_a, 0, 0, dy), (3, hb_b, 0, 0, dy), (3, hb_a, 0, 0, dy), (3, hb_b, 0, 0, dy), (3, hb_b, 0x80, 0, dy)])
        elif beh in ("fusion_heal", "nova_burst"):
            add_fx_anim(aid, [(3, hb_a, 0, 0, -6), (3, hb_b, 0, 0, -8), (3, hb_a, 0, 0, -10), (3, hb_b, 0, 0, -12), (3, hb_b, 0x80, 0, -14)])
        elif beh in ("rush_slash", "rising_upper"):
            add_fx_anim(aid, [(2, hb_a, 0, 0, 0), (2, hb_b, 0, 0, 0), (2, hb_a, 0, 0, 0), (2, hb_b, 0x80, 0, 0)])
        else:
            # Flying projectile loop (projectile_beam, air_volley, blink_assault, super_barrage)
            add_fx_anim(aid, [(2, hb_a, 0, 0, 0), (2, hb_b, 0, 0, 0), (2, hb_a, 0, 0, 0), (2, hb_b, 0, 0, 0), (2, hb_a, 0, 0, 0), (2, hb_b, 0, 0, 0), (2, hb_a, 0, 0, 0), (2, hb_b, 0x80, 0, 0)])

    # Overcharge Giant Spirit Gun animations (89..91 attack, 92..94 charge-orb visual only)
    for ti, aid in enumerate((FX_ANIM_OVERCHARGE_LV9, FX_ANIM_OVERCHARGE_LV10, FX_ANIM_OVERCHARGE_LV11)):
        ha, hb = ov_atk_hbs[ti]
        add_fx_anim(aid, [(2, ha, 0, 0, 0), (2, hb, 0x80, 0, 0)])
    for ti, aid in enumerate((FX_ANIM_OVERCHARGE_CHG_LV9, FX_ANIM_OVERCHARGE_CHG_LV10, FX_ANIM_OVERCHARGE_CHG_LV11)):
        ca, cb = ov_chg_hbs[ti]
        add_fx_anim(aid, [(2, ca, 0, 0, 0), (2, cb, 0x80, 0, 0)])
    add_fx_anim(FX_ANIM_SUPER_FINISH, [(3, super_a, 0, 0, 0), (3, super_b, 0, 0, 0),
                (3, super_a, 0, 0, 0), (3, super_b, 0x80, 0, 0)])
    add_fx_anim(FX_ANIM_SUPER_VISUAL, [(4, visual_a, 0, 0, 0), (4, visual_b, 0, 0, 0),
                (4, visual_a, 0, 0, 0), (4, visual_b, 0x80, 0, 0)])
    add_fx_anim(FX_ANIM_SUPER_IMPACT_VISUAL, [(3, impact_a, 0, 0, 0), (3, impact_b, 0, 0, 0),
                (4, impact_a, 0, 0, 0), (4, impact_b, 0x80, 0, 0)])
    if body_bombs:
        add_fx_anim(FX_ANIM_BODY_BOMBS_VISUAL, [(3, bombs_a, 0, 0, 0), (4, bombs_b, 0, 0, 0),
                    (4, bombs_a, 0, 0, -2), (4, bombs_b, 0x80, 0, -2)])

    fx_anim_bytes = bytes(an_ptrs) + bytes(an_body)
    assert len(fx_anim_bytes) <= 0x1000, f"FX Anim table overflow: {len(fx_anim_bytes)}B"

    return {
        "fx_bank": bytes(fx_bank),
        "fx_meta": fx_meta_bytes,
        "fx_anim": fx_anim_bytes,
        "fx_hbox": fx_hbox_bytes,
        "cur_tile": cur_tile,
    }
