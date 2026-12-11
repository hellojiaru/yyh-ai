# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
"""100% Zero-Copyrighted-Asset Vanilla 1994 Portrait & Dual-Plane Stage Extractor.

Decodes authentic 1994 Mega Drive portraits (11 fighters) and dual-plane battle
stages (8 stages: Plane B far sky + Plane A foreground arena, zero sprites/HUD)
LIVE from the user's own legally provided ROM using:
  1. Direct 4bpp ROM decoding for all 11 portraits (<2ms in RAM).
  2. Headless `hd_client/bin/genesis_plus_gx_hd.dll` + `yyh_gpgx_get_vdp_state`
     for all 8 dual-plane stages, cached per ROM CRC32 inside the OS temp dir
     (never stored inside the repository or release archive).
"""
from __future__ import annotations

import ctypes
import io
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from character_studio.md_vdp import (  # noqa: E402
    decode_col_major_4bpp,
    decode_cram_palette,
    indexed_to_rgba,
    snap_palette,
)
from character_studio.mod_patcher import ROM_FIGHTER_SLOTS  # noqa: E402
from scripts.platform_runtime import resolve_gpgx_core_lib  # noqa: E402

STAGE_IDS: tuple[int, ...] = (0, 2, 4, 6, 8, 10, 12, 14)

# ---- In-Memory ROM & Portrait Cache ----------------------------------------
_ROM_LOCK = threading.Lock()
_ROM_CACHE: dict[tuple[str, float], bytes] = {}
_PORTRAIT_PNG_CACHE: dict[tuple[str, int], bytes] = {}
_STAGE_EXTRACT_LOCK = threading.Lock()
_STAGE_EXTRACTING_CRC: set[str] = set()
_STAGE_READY_CRC: set[str] = set()


def _load_rom_bytes(rom_path: Path) -> bytes:
    p = Path(rom_path)
    mtime = p.stat().st_mtime
    ck = (str(p.resolve()), mtime)
    with _ROM_LOCK:
        if ck in _ROM_CACHE:
            return _ROM_CACHE[ck]
    raw = p.read_bytes()
    # Handle .smd interleaving cleanly if ever passed
    if len(raw) >= 512 and (len(raw) % 16384) == 512:
        raw = raw[512:]
    with _ROM_LOCK:
        _ROM_CACHE.clear()
        _ROM_CACHE[ck] = raw
    return raw


def extract_vanilla_portrait_png(rom_path: Path, rom_crc32: str, char_id: int, scale: int = 4) -> bytes | None:
    """Decode an authentic 1994 32x32 fighter portrait directly from the user's ROM."""
    slot = (int(char_id) - 14) // 2
    if not (0 <= slot < len(ROM_FIGHTER_SLOTS)):
        return None
    ck = (str(rom_crc32).upper(), slot)
    if ck in _PORTRAIT_PNG_CACHE:
        return _PORTRAIT_PNG_CACHE[ck]

    try:
        rom = _load_rom_bytes(rom_path)
        sinfo = ROM_FIGHTER_SLOTS[slot]
        pal_a = int(sinfo["pal_addr"])
        p_addr = int(sinfo["portrait_addr"])
        if pal_a + 32 > len(rom) or p_addr + 512 > len(rom):
            return None
        p1_pal = snap_palette(decode_cram_palette(rom[pal_a : pal_a + 32]))
        port_idx = decode_col_major_4bpp(rom[p_addr : p_addr + 512], 4, 4)
        rgba = np.array(indexed_to_rgba(port_idx, p1_pal), dtype=np.uint8)
        # Crop out the ROM's built-in 1px white/black HUD frame (rows/cols 0, 30, 31)
        # so the authentic 29x29 pixel portrait sits cleanly inside our CSS HUD frame!
        rgba = rgba[1:30, 1:30]
        im = Image.fromarray(rgba, "RGBA")
        if scale > 1:
            im = im.resize((im.width * scale, im.height * scale), Image.Resampling.NEAREST)
        buf = io.BytesIO()
        im.save(buf, format="PNG", optimize=True)
        out = buf.getvalue()
        _PORTRAIT_PNG_CACHE[ck] = out
        return out
    except Exception:
        return None


# ---- Headless VDP Stage Extractor (genesis_plus_gx_hd.dll) ------------------
class _YYH_VdpState(ctypes.Structure):
    _fields_ = [
        ("vram", ctypes.POINTER(ctypes.c_uint8)),
        ("cram", ctypes.POINTER(ctypes.c_uint8)),
        ("vsram", ctypes.POINTER(ctypes.c_uint8)),
        ("sat", ctypes.POINTER(ctypes.c_uint8)),
        ("reg", ctypes.POINTER(ctypes.c_uint8)),
        ("work_ram", ctypes.POINTER(ctypes.c_uint8)),
        ("ntab", ctypes.c_uint16),
        ("ntbb", ctypes.c_uint16),
        ("ntwb", ctypes.c_uint16),
        ("satb", ctypes.c_uint16),
        ("hscb", ctypes.c_uint16),
        ("playfield_shift", ctypes.c_uint8),
        ("playfield_col_mask", ctypes.c_uint8),
        ("playfield_row_mask", ctypes.c_uint16),
        ("hscroll_mask", ctypes.c_uint8),
        ("reserved", ctypes.c_uint8),
    ]


def _stage_cache_dir(rom_crc32: str) -> Path:
    safe_crc = "".join(ch for ch in str(rom_crc32).upper() if ch.isalnum())[:16] or "ROM"
    return Path(tempfile.gettempdir()) / "yyh_vanilla_rom_cache_v1" / safe_crc


def get_cached_vanilla_stage_png(rom_crc32: str, stage_id: int, layer: str) -> bytes | None:
    if layer not in ("a", "b"):
        layer = "b"
    p = _stage_cache_dir(rom_crc32) / f"stage_{int(stage_id):02d}_{layer}.png"
    if p.is_file():
        try:
            return p.read_bytes()
        except Exception:
            return None
    return None


def all_vanilla_stages_cached(rom_crc32: str) -> bool:
    cdir = _stage_cache_dir(rom_crc32)
    return all(
        (cdir / f"stage_{sid:02d}_b.png").is_file() and (cdir / f"stage_{sid:02d}_a.png").is_file()
        for sid in STAGE_IDS
    )


def _decode_vdp_planes(vdp: _YYH_VdpState) -> tuple[Image.Image, Image.Image]:
    """Decode live VDP snapshot into crisp 320x192 Plane B (RGB) + Plane A (RGBA) images."""
    vram_bytes = ctypes.string_at(vdp.vram, 0x10000)
    cram_bytes = ctypes.string_at(vdp.cram, 0x80)
    vsram_bytes = ctypes.string_at(vdp.vsram, 0x80)
    reg_bytes = ctypes.string_at(vdp.reg, 0x20)

    # Decode 64-entry CRAM (GPGX internal 9-bit packed BBBGGGRRR LE words)
    lut36 = np.array([0, 36, 73, 109, 146, 182, 219, 255], dtype=np.uint8)
    cram_u16 = np.frombuffer(cram_bytes, dtype="<u2")
    pal_rgb = np.zeros((64, 3), dtype=np.uint8)
    pal_rgb[:, 0] = lut36[(cram_u16 >> 0) & 7]
    pal_rgb[:, 1] = lut36[(cram_u16 >> 3) & 7]
    pal_rgb[:, 2] = lut36[(cram_u16 >> 6) & 7]

    bg_idx = int(reg_bytes[7]) & 0x3F
    bg_color = pal_rgb[bg_idx]

    # Decode all 2048 8x8 4bpp tiles from LE uint16 VRAM words (exact yyh_hd.c layout!)
    vram_u16 = np.frombuffer(vram_bytes, dtype="<u2")
    # Each tile = 16 uint16 words = 8 rows x 2 words; each word holds 4 pixels MSN->LSN
    tile_words = vram_u16.reshape(2048, 8, 2)
    tiles = np.empty((2048, 8, 8), dtype=np.uint8)
    for w_i in (0, 1):
        w = tile_words[:, :, w_i]
        base_x = w_i * 4
        tiles[:, :, base_x + 0] = (w >> 12) & 0xF
        tiles[:, :, base_x + 1] = (w >> 8) & 0xF
        tiles[:, :, base_x + 2] = (w >> 4) & 0xF
        tiles[:, :, base_x + 3] = w & 0xF

    vs_words = np.frombuffer(vsram_bytes, dtype="<u2")
    vs_a = int(vs_words[0]) & 0x3FF
    vs_b = int(vs_words[1]) & 0x3FF

    hs_base = int(vdp.hscb) // 2
    hs_mask = int(vdp.hscroll_mask)

    def _build_plane_maps(nt_byte_off: int) -> tuple[np.ndarray, np.ndarray]:
        nt_off = nt_byte_off // 2
        nt = vram_u16[nt_off : nt_off + 32 * 64].reshape(32, 64)
        idx_map = np.zeros((256, 512), dtype=np.uint8)
        pal_map = np.zeros((256, 512), dtype=np.uint8)
        for ty in range(32):
            for tx in range(64):
                e = int(nt[ty, tx])
                tid = e & 0x7FF
                hf = (e >> 11) & 1
                vf = (e >> 12) & 1
                pal = (e >> 13) & 3
                t = tiles[tid]
                if hf:
                    t = t[:, ::-1]
                if vf:
                    t = t[::-1, :]
                y0, x0 = ty * 8, tx * 8
                idx_map[y0 : y0 + 8, x0 : x0 + 8] = t
                pal_map[y0 : y0 + 8, x0 : x0 + 8] = pal
        return idx_map, pal_map

    idx_b, pal_b = _build_plane_maps(int(vdp.ntbb))
    idx_a, pal_a = _build_plane_maps(int(vdp.ntab))

    # Active playfield scanlines y_scr = 16..207 (192 lines; clean 320x192, zero HUD/letterbox!)
    W, H = 320, 192
    plane_b_rgb = np.broadcast_to(bg_color, (H, W, 3)).copy()
    plane_a_rgba = np.zeros((H, W, 4), dtype=np.uint8)

    xs = np.arange(W, dtype=np.int32)
    for dy in range(H):
        y_scr = dy + 16
        hs_row = hs_base + (y_scr & hs_mask) * 2
        hs_a = int(np.int16(vram_u16[hs_row]))
        hs_b = int(np.int16(vram_u16[hs_row + 1]))

        py_b = (y_scr + vs_b) & 255
        sx_b = (xs - hs_b) & 511
        cb = idx_b[py_b, sx_b]
        pb = pal_b[py_b, sx_b]
        nz_b = cb != 0
        plane_b_rgb[dy, nz_b] = pal_rgb[pb[nz_b] * 16 + cb[nz_b]]

        py_a = (y_scr + vs_a) & 255
        sx_a = (xs - hs_a) & 511
        ca = idx_a[py_a, sx_a]
        pa = pal_a[py_a, sx_a]
        nz_a = ca != 0
        # Mask out top HUD overlay rows if any tile sits in the top 24px HUD strip
        if dy < 20:
            nz_a[:] = False
        plane_a_rgba[dy, nz_a, :3] = pal_rgb[pa[nz_a] * 16 + ca[nz_a]]
        plane_a_rgba[dy, nz_a, 3] = 255

    im_b = Image.fromarray(plane_b_rgb, "RGB").resize((640, 384), Image.Resampling.NEAREST)
    im_a = Image.fromarray(plane_a_rgba, "RGBA").resize((640, 384), Image.Resampling.NEAREST)
    return im_b, im_a


def extract_all_vanilla_stages_sync(rom_path: Path, rom_crc32: str) -> bool:
    """Headlessly extract all 8 original 1994 dual-plane stages from the user's legal ROM."""
    crc = str(rom_crc32).upper()
    if all_vanilla_stages_cached(crc):
        _STAGE_READY_CRC.add(crc)
        return True

    dll_path = resolve_gpgx_core_lib(ROOT)
    if not dll_path.is_file() or not Path(rom_path).is_file():
        return False

    cdir = _stage_cache_dir(crc)
    cdir.mkdir(parents=True, exist_ok=True)

    # Reuse the proven _LibretroMDCore wrapper from character_studio/video_recorder.py
    from character_studio.video_recorder import _LibretroMDCore, _MD_TO_RETRO_BIT

    rom_bytes = _load_rom_bytes(rom_path)
    core = _LibretroMDCore(bytearray(rom_bytes), dll_path)
    try:
        get_vdp = core.lib.yyh_gpgx_get_vdp_state
        get_vdp.argtypes = [ctypes.POINTER(_YYH_VdpState)]
        get_vdp.restype = None

        START_M = 1 << _MD_TO_RETRO_BIT["Start"]
        C_M = 1 << _MD_TO_RETRO_BIT["C"]

        def tap(mask: int, hold: int = 5, wait: int = 34) -> None:
            for _ in range(hold):
                core.step(mask, 0)
            for _ in range(wait):
                core.step(0, 0)

        # Boot once to Character Select and save checkpoint
        for _ in range(155):
            core.step(0, 0)
        tap(START_M, 6, 38)
        tap(START_M, 6, 38)
        tap(START_M, 6, 38)
        char_sel_state = core.save_state()

        vdp = _YYH_VdpState()
        for sid in STAGE_IDS:
            core.load_state(char_sel_state)
            in_battle = False
            for attempt in range(28):
                core.w8(0xFFA100, 4); core.w8(0xFFA103, 11)
                core.w8(0xFFA108, 0); core.w8(0xFFA10B, 0)
                core.w8(0xFFA10C, 1); core.w8(0xFFA10F, 2)
                core.w8(0xFFA110, 4); core.w8(0xFFA111, 11)
                core.w8(0xFFA114, 0); core.w8(0xFFA115, 0)
                core.w8(0xFFA140, 4); core.w8(0xFFA141, 11)
                core.w8(0xFFA160, 0); core.w8(0xFFA161, 0)
                core.w8(0xFFA061, sid)
                if core.r16(0xFF8404) == 0x100 and core.r16(0xFF9004) == 0x100 and core.rs16(0xFF8478) == 223:
                    in_battle = True
                    break
                tap(START_M if (attempt % 2 == 0) else C_M, 5, 24)

            if not in_battle:
                continue

            # Let Round 1 fade-in finish so CRAM palette is at 100% full brightness
            for _ in range(140):
                core.step(0, 0)

            get_vdp(ctypes.byref(vdp))
            im_b, im_a = _decode_vdp_planes(vdp)
            tmp_b = cdir / f"stage_{sid:02d}_b.tmp.png"
            tmp_a = cdir / f"stage_{sid:02d}_a.tmp.png"
            im_b.save(tmp_b, format="PNG", optimize=True)
            im_a.save(tmp_a, format="PNG", optimize=True)
            tmp_b.replace(cdir / f"stage_{sid:02d}_b.png")
            tmp_a.replace(cdir / f"stage_{sid:02d}_a.png")

        _STAGE_READY_CRC.add(crc)
        return True
    finally:
        core.close()


def ensure_vanilla_stages_async(rom_path: Path, rom_crc32: str, on_done: Any = None) -> None:
    """Kick off background extraction of the 8 vanilla 1994 stages if not cached yet."""
    crc = str(rom_crc32).upper()
    if all_vanilla_stages_cached(crc):
        _STAGE_READY_CRC.add(crc)
        return
    with _STAGE_EXTRACT_LOCK:
        if crc in _STAGE_EXTRACTING_CRC:
            return
        _STAGE_EXTRACTING_CRC.add(crc)

    def _worker() -> None:
        try:
            extract_all_vanilla_stages_sync(rom_path, crc)
        except Exception:
            pass
        finally:
            with _STAGE_EXTRACT_LOCK:
                _STAGE_EXTRACTING_CRC.discard(crc)
            if callable(on_done):
                try:
                    on_done()
                except Exception:
                    pass

    threading.Thread(target=_worker, daemon=True).start()


def are_vanilla_stages_ready(rom_crc32: str) -> bool:
    crc = str(rom_crc32).upper()
    if crc in _STAGE_READY_CRC:
        return True
    if all_vanilla_stages_cached(crc):
        _STAGE_READY_CRC.add(crc)
        return True
    return False
