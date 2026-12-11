# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Pure-RAM High-Speed 60 FPS Audio+Video Showcase Recorder via `genesis_plus_gx_hd.dll` (v2.0).

100% Zero-Modified-ROM Compliance:
  - Builds a volatile `.yyhpatch` (single Mod OR Dual Mod via `opponent_mod_id` — supports both 3MB and
    full 4MB concurrent multi-mod expansion!), applies it strictly to an in-memory ROM buffer, and feeds
    that buffer directly to `hd_client/bin/genesis_plus_gx_hd.dll` (`retro_load_game`).
  - Captures exact 60 FPS RGB565 video + 44.1 kHz stereo PCM audio purely in memory (~2.5s for a full
    multi-move showcase!), renders crisp integer nearest-neighbor upscale (default 4x = 1280x896),
    optional move-title subtitle bar, and optional real 68000 `$08/$0C/$28/$2A/$3E` hitbox overlay,
    then encodes a web-ready H.264/AAC MP4 via `ffmpeg`.
  - Runs the Libretro DLL inside an isolated worker subprocess so the Studio HTTP server never suffers
    global C-DLL state leakage or GIL stalls.
"""
from __future__ import annotations

import ctypes
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .bizhawk_harness import build_default_scenarios, compile_input_macro
from .mod_patcher import (
    ROM_FIGHTER_SLOTS,
    build_multi_mod_runtime_patch,
    build_runtime_mod_patch_from_yyhchar,
    verify_official_rom,
)
from .project_io import REPO_DIR, export_yyhchar_bytes, load_project_json, project_dir

try:
    from scripts.platform_runtime import (
        cjk_font_candidates as _pr_cjk_fonts,
        find_ffmpeg as _pr_find_ffmpeg,
        resolve_gpgx_core_lib as _resolve_gpgx_lib,
    )
    GENESIS_CORE_DLL = _resolve_gpgx_lib(REPO_DIR)
except Exception:
    _pr_cjk_fonts = None
    _pr_find_ffmpeg = None
    GENESIS_CORE_DLL = REPO_DIR / "hd_client" / "bin" / (
        "genesis_plus_gx_hd.dll" if sys.platform == "win32" else (
            "libgenesis_plus_gx_hd.dylib" if sys.platform == "darwin" else "libgenesis_plus_gx_hd.so"
        )
    )
MD_W, MD_H = 320, 224

# Exact Genesis Plus GX Libretro button mapping (verified against libretro.c lines 475..482 & 2956)
_MD_TO_RETRO_BIT: dict[str, int] = {
    "B": 0,       # RETRO_DEVICE_ID_JOYPAD_B
    "A": 1,       # RETRO_DEVICE_ID_JOYPAD_Y -> MD A
    "Mode": 2,    # RETRO_DEVICE_ID_JOYPAD_SELECT
    "Start": 3,   # RETRO_DEVICE_ID_JOYPAD_START
    "Up": 4,      # RETRO_DEVICE_ID_JOYPAD_UP
    "Down": 5,    # RETRO_DEVICE_ID_JOYPAD_DOWN
    "Left": 6,    # RETRO_DEVICE_ID_JOYPAD_LEFT
    "Right": 7,   # RETRO_DEVICE_ID_JOYPAD_RIGHT
    "C": 8,       # RETRO_DEVICE_ID_JOYPAD_A -> MD C
    "Y": 9,       # RETRO_DEVICE_ID_JOYPAD_X -> MD Y
    "X": 10,      # RETRO_DEVICE_ID_JOYPAD_L -> MD X
    "Z": 11,      # RETRO_DEVICE_ID_JOYPAD_R -> MD Z
}


def _find_ffmpeg() -> str:
    if _pr_find_ffmpeg is not None:
        exe = _pr_find_ffmpeg(REPO_DIR)
        if exe:
            return exe
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        pass
    raise FileNotFoundError("未找到 ffmpeg 可执行文件（请安装 ffmpeg 或 imageio-ffmpeg）")


def _load_cjk_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    cands = (
        _pr_cjk_fonts()
        if _pr_cjk_fonts is not None
        else (
            r"C:\Windows\Fonts\msyhbd.ttc",
            r"C:\Windows\Fonts\msyh.ttc",
            r"C:\Windows\Fonts\simhei.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            "/System/Library/Fonts/PingFang.ttc",
            "/System/Library/Fonts/Hiragino Sans GB.ttc",
            "/System/Library/Fonts/STHeiti Medium.ttc",
        )
    )
    for cand in cands:
        if Path(cand).exists():
            try:
                return ImageFont.truetype(cand, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _apply_yyhpatch_to_ram(orig_rom: bytes, patch_bytes: bytes) -> bytearray:
    """Apply a `.yyhpatch` v1 binary delta strictly into a volatile Python bytearray (supports 3MB & 4MB)."""
    if len(patch_bytes) < 16 or patch_bytes[:4] != b"YYHP":
        raise ValueError("无效的 .yyhpatch 魔数头")
    ver, _crc_int, n_chunks = struct.unpack_from("<III", patch_bytes, 4)
    if ver != 1:
        raise ValueError(f"不支持的 .yyhpatch 版本: {ver}")
    chunks: list[tuple[int, bytes]] = []
    pos = 16
    max_end = len(orig_rom)
    for _ in range(n_chunks):
        off, clen = struct.unpack_from("<II", patch_bytes, pos)
        pos += 8
        pl = patch_bytes[pos : pos + clen]
        pos += clen
        chunks.append((off, pl))
        if off + clen > max_end:
            max_end = off + clen
    out_sz = 0x400000 if max_end > len(orig_rom) else len(orig_rom)
    buf = bytearray(b"\xFF" * out_sz)
    buf[: len(orig_rom)] = orig_rom
    for off, pl in chunks:
        buf[off : off + len(pl)] = pl
    return buf


def _frame_dict_to_mask(fr: dict[str, bool] | None) -> int:
    if not fr:
        return 0
    m = 0
    for k, v in fr.items():
        if v and k in _MD_TO_RETRO_BIT:
            m |= 1 << _MD_TO_RETRO_BIT[k]
    return m


# --- Libretro C Structs ---
class _RetroGameInfoExt(ctypes.Structure):
    _fields_ = [
        ("full_path", ctypes.c_char_p),
        ("archive_path", ctypes.c_char_p),
        ("archive_file", ctypes.c_char_p),
        ("dir", ctypes.c_char_p),
        ("name", ctypes.c_char_p),
        ("ext", ctypes.c_char_p),
        ("meta", ctypes.c_char_p),
        ("data", ctypes.c_void_p),
        ("size", ctypes.c_size_t),
        ("file_in_archive", ctypes.c_bool),
        ("persistent_data", ctypes.c_bool),
    ]


class _RetroGameInfo(ctypes.Structure):
    _fields_ = [
        ("path", ctypes.c_char_p),
        ("data", ctypes.c_void_p),
        ("size", ctypes.c_size_t),
        ("meta", ctypes.c_char_p),
    ]


class _RetroGameGeometry(ctypes.Structure):
    _fields_ = [
        ("base_width", ctypes.c_uint),
        ("base_height", ctypes.c_uint),
        ("max_width", ctypes.c_uint),
        ("max_height", ctypes.c_uint),
        ("aspect_ratio", ctypes.c_float),
    ]


class _RetroSystemTiming(ctypes.Structure):
    _fields_ = [
        ("fps", ctypes.c_double),
        ("sample_rate", ctypes.c_double),
    ]


class _RetroSystemAvInfo(ctypes.Structure):
    _fields_ = [
        ("geometry", _RetroGameGeometry),
        ("timing", _RetroSystemTiming),
    ]


class _RetroVariable(ctypes.Structure):
    _fields_ = [
        ("key", ctypes.c_char_p),
        ("value", ctypes.c_char_p),
    ]


class _LibretroMDCore:
    """Minimal pure-RAM ctypes driver for `genesis_plus_gx_hd.dll` (RGB565 video + stereo int16 audio + WRAM)."""

    def __init__(self, rom_buf: bytearray, dll_path: Path = GENESIS_CORE_DLL) -> None:
        if not dll_path.exists():
            raise FileNotFoundError(f"未找到原生 MD 核心: {dll_path}")
        if hasattr(os, "add_dll_directory"):
            os.add_dll_directory(str(dll_path.parent))
        self.lib = ctypes.CDLL(str(dll_path))
        self._rom_keepalive = (ctypes.c_ubyte * len(rom_buf)).from_buffer(rom_buf)
        self._rom_bytes = rom_buf
        self.sys_dir_b = str(dll_path.parent).encode("utf-8")

        self.pad_mask = [0, 0, 0, 0]
        self.latest_rgb = np.zeros((MD_H, MD_W, 3), dtype=np.uint8)
        self.audio_chunks: list[bytes] = []
        self.capturing_audio = False

        # Bind callbacks (must retain Python references on `self` to avoid GC!)
        ENV_CB = ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_uint, ctypes.c_void_p)
        VID_CB = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint, ctypes.c_size_t)
        AUD1_CB = ctypes.CFUNCTYPE(None, ctypes.c_int16, ctypes.c_int16)
        AUDB_CB = ctypes.CFUNCTYPE(ctypes.c_size_t, ctypes.POINTER(ctypes.c_int16), ctypes.c_size_t)
        POLL_CB = ctypes.CFUNCTYPE(None)
        INP_CB = ctypes.CFUNCTYPE(ctypes.c_int16, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint)
        LOG_CB = ctypes.CFUNCTYPE(None, ctypes.c_int, ctypes.c_char_p)

        self._vars_map = {
            b"genesis_plus_gx_render": b"single field",
            b"genesis_plus_gx_bram": b"per game",
            b"genesis_plus_gx_overscan": b"disabled",
            b"genesis_plus_gx_ym2612": b"mame (ym2612)",
            b"genesis_plus_gx_sound_output": b"stereo",
        }
        self._cb_log = LOG_CB(lambda _lvl, _fmt: None)

        self._game_info_ext = _RetroGameInfoExt(
            full_path=None,
            archive_path=None,
            archive_file=None,
            dir=self.sys_dir_b,
            name=b"YuYuHakusho_MakyouToitsusen_Japan",
            ext=b"md",
            meta=None,
            data=ctypes.addressof(self._rom_keepalive),
            size=len(rom_buf),
            file_in_archive=True,
            persistent_data=False,
        )

        def _env(cmd: int, data: int) -> bool:
            if cmd == 10:  # SET_PIXEL_FORMAT
                fmt = ctypes.cast(data, ctypes.POINTER(ctypes.c_int)).contents.value
                return fmt == 2  # RGB565
            if cmd in (9, 31):  # GET_SYSTEM_DIRECTORY / GET_SAVE_DIRECTORY
                ctypes.cast(data, ctypes.POINTER(ctypes.c_char_p)).contents.value = self.sys_dir_b
                return True
            if cmd == 15:  # GET_VARIABLE
                v = ctypes.cast(data, ctypes.POINTER(_RetroVariable)).contents
                key = v.key
                v.value = None
                if key in self._vars_map:
                    v.value = self._vars_map[key]
                    return True
                return False
            if cmd == 17:  # GET_VARIABLE_UPDATE
                ctypes.cast(data, ctypes.POINTER(ctypes.c_bool)).contents.value = False
                return True
            if cmd == 27:  # GET_LOG_INTERFACE
                ctypes.cast(data, ctypes.POINTER(ctypes.c_void_p)).contents.value = ctypes.cast(
                    self._cb_log, ctypes.c_void_p
                ).value
                return True
            if cmd == (51 | 0x10000):  # GET_INPUT_BITMASKS
                return True
            if cmd == 66:  # GET_GAME_INFO_EXT
                if self._game_info_ext.data:
                    ctypes.cast(data, ctypes.POINTER(ctypes.c_void_p)).contents.value = ctypes.addressof(
                        self._game_info_ext
                    )
                    return True
                return False
            return False

        def _vid(data_ptr: int, w: int, h: int, pitch: int) -> None:
            if not data_ptr or w == 0 or h == 0 or pitch < 2:
                return
            w_cl = min(MD_W, int(w))
            h_cl = min(MD_H, int(h))
            stride_u16 = int(pitch) // 2
            if stride_u16 < w_cl:
                return
            raw = np.ctypeslib.as_array(
                ctypes.cast(data_ptr, ctypes.POINTER(ctypes.c_uint16)),
                shape=(h_cl, stride_u16),
            )[:, :w_cl]
            r5 = ((raw >> 11) & 0x1F).astype(np.uint8)
            g6 = ((raw >> 5) & 0x3F).astype(np.uint8)
            b5 = (raw & 0x1F).astype(np.uint8)
            x_off = (MD_W - w_cl) // 2
            y_off = (MD_H - h_cl) // 2
            if x_off > 0 or y_off > 0:
                self.latest_rgb.fill(0)
            self.latest_rgb[y_off : y_off + h_cl, x_off : x_off + w_cl, 0] = (r5 << 3) | (r5 >> 2)
            self.latest_rgb[y_off : y_off + h_cl, x_off : x_off + w_cl, 1] = (g6 << 2) | (g6 >> 4)
            self.latest_rgb[y_off : y_off + h_cl, x_off : x_off + w_cl, 2] = (b5 << 3) | (b5 >> 2)

        def _aud1(l: int, r: int) -> None:
            if self.capturing_audio:
                self.audio_chunks.append(struct.pack("<hh", l, r))

        def _audb(ptr: Any, nframes: int) -> int:
            if self.capturing_audio and nframes > 0 and ptr:
                self.audio_chunks.append(ctypes.string_at(ptr, int(nframes) * 4))
            return int(nframes)

        def _poll() -> None:
            pass

        def _inp(port: int, device: int, index: int, bid: int) -> int:
            if port >= 4 or (device & 0xFF) != 1:
                return 0
            mask = self.pad_mask[port]
            if bid == 256:  # JOYPAD_MASK
                return mask & 0xFFFF
            if bid < 16:
                return 1 if (mask & (1 << bid)) else 0
            return 0

        self._cb_env = ENV_CB(_env)
        self._cb_vid = VID_CB(_vid)
        self._cb_aud1 = AUD1_CB(_aud1)
        self._cb_audb = AUDB_CB(_audb)
        self._cb_poll = POLL_CB(_poll)
        self._cb_inp = INP_CB(_inp)

        self.lib.retro_set_environment(self._cb_env)
        self.lib.retro_set_video_refresh(self._cb_vid)
        self.lib.retro_set_audio_sample(self._cb_aud1)
        self.lib.retro_set_audio_sample_batch(self._cb_audb)
        self.lib.retro_set_input_poll(self._cb_poll)
        self.lib.retro_set_input_state(self._cb_inp)
        self.lib.retro_init()

        self.lib.retro_load_game.argtypes = [ctypes.POINTER(_RetroGameInfo)]
        self.lib.retro_load_game.restype = ctypes.c_bool
        gi = _RetroGameInfo(
            path=b"YuYuHakusho_MakyouToitsusen_Japan.md",
            data=ctypes.addressof(self._rom_keepalive),
            size=len(rom_buf),
            meta=None,
        )
        if not self.lib.retro_load_game(ctypes.byref(gi)):
            self.lib.retro_deinit()
            raise RuntimeError("genesis_plus_gx_hd.dll retro_load_game 失败")
        self._game_info_ext.data = 0

        # Enable 6-button Mega Drive controllers on Ports 1 & 2 (RETRO_DEVICE_MDPAD_6B = 513)
        self.lib.retro_set_controller_port_device.argtypes = [ctypes.c_uint, ctypes.c_uint]
        self.lib.retro_set_controller_port_device(0, 513)
        self.lib.retro_set_controller_port_device(1, 513)

        av = _RetroSystemAvInfo()
        self.lib.retro_get_system_av_info.argtypes = [ctypes.POINTER(_RetroSystemAvInfo)]
        self.lib.retro_get_system_av_info(ctypes.byref(av))
        self.fps = float(av.timing.fps) if av.timing.fps > 20 else 60.0
        self.sample_rate = int(round(av.timing.sample_rate)) if av.timing.sample_rate > 8000 else 44100

        self.lib.retro_get_memory_data.argtypes = [ctypes.c_uint]
        self.lib.retro_get_memory_data.restype = ctypes.c_void_p
        self.lib.retro_get_memory_size.argtypes = [ctypes.c_uint]
        self.lib.retro_get_memory_size.restype = ctypes.c_size_t
        wram_ptr = self.lib.retro_get_memory_data(2)  # RETRO_MEMORY_SYSTEM_RAM
        wram_sz = int(self.lib.retro_get_memory_size(2))
        if not wram_ptr or wram_sz < 0x10000:
            raise RuntimeError(f"无法获取 MD 68000 WRAM 指针 (size={wram_sz})")
        self.wram = (ctypes.c_ubyte * wram_sz).from_address(wram_ptr)

        self.lib.retro_serialize_size.restype = ctypes.c_size_t
        self.lib.retro_serialize.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        self.lib.retro_serialize.restype = ctypes.c_bool
        self.lib.retro_unserialize.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        self.lib.retro_unserialize.restype = ctypes.c_bool
        self.state_size = int(self.lib.retro_serialize_size())

    # --- 16-bit byte-swapped 68000 WRAM helpers ($FF0000..$FFFFFF) ---
    def r8(self, addr: int) -> int:
        return int(self.wram[(addr & 0xFFFF) ^ 1])

    def w8(self, addr: int, val: int) -> None:
        self.wram[(addr & 0xFFFF) ^ 1] = val & 0xFF

    def r16(self, addr: int) -> int:
        return (self.r8(addr) << 8) | self.r8(addr + 1)

    def rs16(self, addr: int) -> int:
        v = self.r16(addr)
        return v - 0x10000 if v >= 0x8000 else v

    def w16(self, addr: int, val: int) -> None:
        self.w8(addr, (val >> 8) & 0xFF)
        self.w8(addr + 1, val & 0xFF)

    def r32(self, addr: int) -> int:
        return (self.r16(addr) << 16) | self.r16(addr + 2)

    def rs32(self, addr: int) -> int:
        v = self.r32(addr)
        return v - 0x100000000 if v >= 0x80000000 else v

    def rom_u8(self, addr: int) -> int:
        if 0 <= addr < len(self._rom_bytes):
            return self._rom_bytes[addr]
        return 0

    def rom_u16(self, addr: int) -> int:
        if 0 <= addr + 1 < len(self._rom_bytes):
            return (self._rom_bytes[addr] << 8) | self._rom_bytes[addr + 1]
        return 0

    def step(self, p1_mask: int = 0, p2_mask: int = 0) -> None:
        self.pad_mask[0] = p1_mask
        self.pad_mask[1] = p2_mask
        self.lib.retro_run()

    def save_state(self) -> bytes:
        buf = ctypes.create_string_buffer(self.state_size)
        if not self.lib.retro_serialize(buf, self.state_size):
            raise RuntimeError("retro_serialize 失败")
        return buf.raw

    def load_state(self, raw: bytes) -> None:
        buf = ctypes.create_string_buffer(raw, len(raw))
        if not self.lib.retro_unserialize(buf, len(raw)):
            raise RuntimeError("retro_unserialize 失败")

    def close(self) -> None:
        try:
            self.lib.retro_unload_game()
            self.lib.retro_deinit()
        except Exception:
            pass


def _draw_live_hitboxes_on_rgb(core: _LibretroMDCore, img: Image.Image, scale: int) -> None:
    """Draw real 1994 68000 hardware hitboxes (`$08/$0C/$28/$2A/$3E`) directly on the upscaled PIL frame."""
    dr = ImageDraw.Draw(img, "RGBA")

    def draw_one(base: int, is_sub: bool) -> None:
        if core.r16(base + 0x04) != 0x0100:
            return
        htbl = core.r32(base + 0x8C)
        atbl = core.r32(base + 0x50)
        if htbl < 0x10000 or atbl < 0x10000:
            return
        mot = core.r8(base + 0x5F)
        aidx = core.r8(base + 0x59)
        aoff = core.rom_u16(atbl + mot * 2)
        hb_slot = core.rom_u8(atbl + aoff + aidx * 8 + 1)
        flg = core.rom_u8(htbl + hb_slot * 4)
        off = core.rom_u16(htbl + hb_slot * 4 + 2)
        if flg == 0 or off >= 0x4000:
            return
        sx = core.rs16(base + 0x08) - 128
        sy = core.rs16(base + 0x0C) - 128
        ddx = core.rs16(base + 0x28)
        ddy = core.rs16(base + 0x2A)
        sc_raw = core.r16(base + 0x3E)
        sc = (sc_raw / 256.0) if (0x80 <= sc_raw <= 0x140) else 1.0
        attr_hi = core.r8(base + 0x24)
        hflip = (attr_hi & 0x08) != 0
        vflip = (attr_hi & 0x10) != 0
        p = htbl + off

        def box(b0: int, b1: int, b2: int, b3: int, line_c: tuple[int, int, int, int], fill_c: tuple[int, int, int, int]) -> None:
            hw = (b0 & 0x7F) * sc
            cx = -(b1 - 0x80) if hflip else (b1 - 0x80)
            hh = b2 * sc
            cy = -(b3 - 0x80) if vflip else (b3 - 0x80)
            bxc = sx + (ddx + cx) * sc
            byc = sy + (ddy + cy) * sc
            x0, y0 = int(round((bxc - hw) * scale)), int(round((byc - hh) * scale))
            x1, y1 = int(round((bxc + hw) * scale)), int(round((byc + hh) * scale))
            if x1 >= 0 and x0 < MD_W * scale and y1 >= 0 and y0 < MD_H * scale:
                dr.rectangle([x0, y0, x1, y1], fill=fill_c, outline=line_c, width=max(1, scale // 2))

        def read_list(line_c: tuple[int, int, int, int], fill_c: tuple[int, int, int, int]) -> None:
            nonlocal p
            for _ in range(6):
                b0, b1, b2, b3 = core.rom_u8(p), core.rom_u8(p + 1), core.rom_u8(p + 2), core.rom_u8(p + 3)
                p += 4
                box(b0, b1, b2, b3, line_c, fill_c)
                if b0 & 0x80:
                    break

        if flg & 0x40:
            p += 4
            read_list((255, 51, 68, 240) if not is_sub else (255, 110, 34, 240), (255, 34, 51, 65))
        if flg & 0x20:
            read_list((255, 221, 51, 180), (255, 221, 51, 35))
        if flg & 0x10:
            read_list((51, 170, 255, 210), (34, 136, 255, 45))
        if (flg & 0x08) and not is_sub:
            box(core.rom_u8(p), core.rom_u8(p + 1), core.rom_u8(p + 2), core.rom_u8(p + 3), (51, 238, 136, 200), (34, 221, 119, 35))

    for fb in (0xFF8400, 0xFF9000):
        draw_one(fb, False)
        for sub in (1, 2, 3):
            draw_one(fb + sub * 0x100, True)


def _boot_to_clean_battle(core: _LibretroMDCore, p1_rom_idx: int, p2_rom_idx: int, stage_id: int = 6) -> bytes:
    """Fast headless navigation from Genesis reset into live 1v1 Round 1 Battle, returning a pristine snapshot."""
    START_M = 1 << _MD_TO_RETRO_BIT["Start"]
    C_M = 1 << _MD_TO_RETRO_BIT["C"]

    def tap(mask: int, hold: int = 5, wait: int = 36) -> None:
        for _ in range(hold):
            core.step(mask, 0)
        for _ in range(wait):
            core.step(0, 0)

    # Skip Sega/Treasure logos -> Title -> Main Menu -> VS 2P -> Character Select
    for _ in range(160):
        core.step(0, 0)
    tap(START_M, 6, 40)
    tap(START_M, 6, 40)
    tap(START_M, 6, 40)

    p2_pal = 1 if p2_rom_idx == p1_rom_idx else 0
    in_battle = False
    for attempt in range(32):
        # Force match roster & stage in RAM during menu/character select so battle spawns exact P1 vs P2!
        core.w8(0xFFA100, p1_rom_idx); core.w8(0xFFA103, p2_rom_idx)
        core.w8(0xFFA108, 0);          core.w8(0xFFA10B, p2_pal)
        core.w8(0xFFA10C, 1);          core.w8(0xFFA10F, 2)
        core.w8(0xFFA110, p1_rom_idx); core.w8(0xFFA111, p2_rom_idx)
        core.w8(0xFFA114, 0);          core.w8(0xFFA115, p2_pal)
        core.w8(0xFFA140, p1_rom_idx); core.w8(0xFFA141, p2_rom_idx)
        core.w8(0xFFA160, 0);          core.w8(0xFFA161, p2_pal)
        core.w8(0xFFA061, stage_id)

        if core.r16(0xFF8404) == 0x100 and core.r16(0xFF9004) == 0x100 and core.rs16(0xFF8478) == 223:
            in_battle = True
            break
        tap(START_M if (attempt % 2 == 0) else C_M, 5, 28)

    if not in_battle:
        raise RuntimeError("原生 MD 核心未能在预期步数内进入 1v1 战斗场景")

    # Wait out Round 1 intro fade-in & READY/FIGHT banners cleanly (P1=Pad1, P2=Pad2!)
    for _ in range(350):
        core.w8(0xFF8476, 0)
        core.w8(0xFF9076, 1)
        core.step(0, 0)

    return core.save_state()


def _run_worker_payload(job: dict[str, Any]) -> dict[str, Any]:
    """Execute the complete Libretro recording job inside the current process."""
    t0 = time.perf_counter()
    rom_buf = _apply_yyhpatch_to_ram(
        Path(job["official_rom_path"]).read_bytes(),
        Path(job["patch_path"]).read_bytes(),
    )
    p1_rom_idx = int(job["p1_rom_idx"])
    p2_rom_idx = int(job["p2_rom_idx"])
    stage_id = int(job.get("stage_id", 6))
    scale = max(1, min(4, int(job.get("scale", 4))))
    show_banner = bool(job.get("show_banner", True))
    draw_hitboxes = bool(job.get("draw_hitboxes", False))
    out_mp4 = Path(job["out_mp4"])
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg_exe = _find_ffmpeg()

    out_w, out_h = MD_W * scale, MD_H * scale
    font_title = _load_cjk_font(max(14, 7 * scale))
    font_sub = _load_cjk_font(max(11, 5 * scale))

    core = _LibretroMDCore(rom_buf)
    try:
        clean_state = _boot_to_clean_battle(core, p1_rom_idx, p2_rom_idx, stage_id=stage_id)

        with tempfile.TemporaryDirectory(prefix="yyh_rec_mux_") as td:
            raw_vid_path = Path(td) / "video.rgb24"
            raw_wav_path = Path(td) / "audio.wav"
            vf = raw_vid_path.open("wb")
            total_frames = 0
            sc_summaries: list[dict[str, Any]] = []

            for sc in job["scenarios"]:
                core.load_state(clean_state)
                x1 = 875
                x2 = x1 + int(sc["dist"])
                core.w16(0xFF8440, x1);           core.w16(0xFF9040, x2)
                core.w16(0xFF849C, 0x140);        core.w16(0xFF909C, 0x140)
                core.w16(0xFF8444, 0x140);        core.w16(0xFF9044, 0x140)
                core.w8(0xFF8461, 0);             core.w8(0xFF9061, 1)
                core.w16(0xFF8478, sc["p1_hp"]);  core.w16(0xFF847A, sc["p1_hp"]); core.w16(0xFF84B8, sc["p1_sp"])
                core.w16(0xFF9078, sc["p2_hp"]);  core.w16(0xFF907A, sc["p2_hp"]); core.w16(0xFF90B8, sc["p2_sp"])
                core.w8(0xFF8476, 0);             core.w8(0xFF9076, 1)
                # Let camera settle cleanly before starting A/V capture
                core.capturing_audio = False
                for _ in range(14):
                    core.step(0, 0)

                p1_masks = [_frame_dict_to_mask(fr) for fr in sc["p1_seq"]]
                p2_masks = [_frame_dict_to_mask(fr) for fr in sc["p2_seq"]]
                trig_dist = int(sc.get("trig_dist", -1))
                p1_delay = int(sc.get("p1_delay", 0))
                p1_started = (trig_dist < 0 and p1_delay == 0)
                p1_i, p2_i = 0, 0
                obs_total = max(len(p1_masks), len(p2_masks)) + int(sc["obs"])
                banner_txt = str(sc.get("title") or sc["name"])
                sub_txt = str(sc.get("subtitle") or "")

                # Pre-render static banner overlay once per scenario (fast!)
                banner_overlay: Image.Image | None = None
                if show_banner:
                    bh = max(24, 14 * scale)
                    banner_overlay = Image.new("RGBA", (out_w, bh), (10, 14, 28, 195))
                    bdr = ImageDraw.Draw(banner_overlay)
                    bdr.rectangle([0, 0, out_w, 2], fill=(56, 189, 248, 220))
                    bdr.text((12, max(2, (bh - 8 * scale) // 2)), banner_txt, fill=(254, 240, 138, 255), font=font_title)
                    if sub_txt:
                        bdr.text((out_w - 12 - len(sub_txt) * max(7, 4 * scale), max(4, (bh - 6 * scale) // 2)), sub_txt, fill=(186, 230, 253, 255), font=font_sub)

                p2_delay = int(sc.get("p2_delay", 0))
                p2_min_hp = int(sc["p2_hp"])
                core.capturing_audio = True
                for f in range(obs_total):
                    if not p1_started:
                        if trig_dist >= 0:
                            gx = core.r16(0xFF8440)
                            for pb in (0xFF9100, 0xFF9200, 0xFF9300):
                                if core.r16(pb + 0x04) == 0x100 and core.rs32(pb + 0x10) < 0:
                                    dx = core.r16(pb + 0x40) - gx
                                    if 32 <= dx <= trig_dist:
                                        p1_started = True
                                        break
                        elif f >= p1_delay:
                            p1_started = True

                    m1 = p1_masks[p1_i] if (p1_started and p1_i < len(p1_masks)) else 0
                    if p1_started and p1_i < len(p1_masks):
                        p1_i += 1
                    p2_started = f >= p2_delay
                    m2 = p2_masks[p2_i] if (p2_started and p2_i < len(p2_masks)) else 0
                    if p2_started and p2_i < len(p2_masks):
                        p2_i += 1

                    core.step(m1, m2)
                    hp2 = core.rs16(0xFF9078)
                    if hp2 < p2_min_hp:
                        p2_min_hp = hp2

                    # Nearest-neighbor exact integer upscale in NumPy (ultra-fast!)
                    if scale > 1:
                        up = np.repeat(np.repeat(core.latest_rgb, scale, axis=0), scale, axis=1)
                    else:
                        up = core.latest_rgb

                    if draw_hitboxes or banner_overlay is not None:
                        im = Image.fromarray(up, mode="RGB")
                        if draw_hitboxes:
                            _draw_live_hitboxes_on_rgb(core, im, scale)
                        if banner_overlay is not None:
                            im.paste(banner_overlay, (0, out_h - banner_overlay.height), banner_overlay)
                        vf.write(im.tobytes())
                    else:
                        vf.write(up.tobytes())
                    total_frames += 1

                core.capturing_audio = False
                sc_summaries.append({
                    "name": sc["name"],
                    "frames": obs_total,
                    "p2_damage_dealt": int(sc["p2_hp"]) - p2_min_hp,
                })

            vf.close()

            # Write stereo 16-bit WAV audio
            with wave.open(str(raw_wav_path), "wb") as wf:
                wf.setnchannels(2)
                wf.setsampwidth(2)
                wf.setframerate(core.sample_rate)
                for ch in core.audio_chunks:
                    wf.writeframes(ch)

            # Mux crisp H.264 MP4 + AAC stereo audio via ffmpeg
            ff_cmd = [
                ffmpeg_exe, "-y",
                "-f", "rawvideo", "-pix_fmt", "rgb24",
                "-s", f"{out_w}x{out_h}",
                "-r", f"{core.fps:.4f}",
                "-i", str(raw_vid_path),
                "-i", str(raw_wav_path),
                "-c:v", "libx264", "-preset", "fast", "-crf", "17",
                "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k",
                "-shortest", "-movflags", "+faststart",
                str(out_mp4),
            ]
            ff = subprocess.run(ff_cmd, capture_output=True, text=True, timeout=120)
            if ff.returncode != 0 or not out_mp4.exists():
                raise RuntimeError(f"ffmpeg 封装 MP4 失败 (rc={ff.returncode}): {ff.stderr[-400:]}")

            return {
                "ok": True,
                "mp4_path": str(out_mp4),
                "size_bytes": out_mp4.stat().st_size,
                "width": out_w,
                "height": out_h,
                "fps": round(core.fps, 3),
                "sample_rate": core.sample_rate,
                "total_frames": total_frames,
                "duration_sec": round(total_frames / max(1.0, core.fps), 2),
                "elapsed_sec": round(time.perf_counter() - t0, 2),
                "scenarios": sc_summaries,
            }
    finally:
        core.close()


def record_showcase_video(
    pid: str,
    *,
    scenarios: list[dict[str, Any]] | None = None,
    opponent_slot: int | None = None,
    opponent_mod_id: str | None = None,
    out_path: str | Path | None = None,
    scale: int = 4,
    show_banner: bool = True,
    draw_hitboxes: bool = False,
    stage_id: int = 6,
    base_rom: str | Path | None = None,
    timeout_sec: int = 180,
) -> dict[str, Any]:
    """Record a crisp 60 FPS audio+video MP4 showcase of any Original Character or Vanilla Fighter Mod
    (including Dual-Mod P1 vs P2 via `opponent_mod_id` — supports full 4MB multi-mod!) strictly in RAM!"""
    if not GENESIS_CORE_DLL.exists():
        raise FileNotFoundError(f"未找到原生录屏核心: {GENESIS_CORE_DLL}")

    proj = load_project_json(pid)
    rom_info = verify_official_rom(base_rom)
    is_vanilla = proj.get("project_kind") == "vanilla_mod" and proj.get("vanilla_slot") is not None
    p1_slot = int(proj["vanilla_slot"]) if is_vanilla else 3
    p1_rom_idx = ROM_FIGHTER_SLOTS[p1_slot]["rom_idx"]
    p1_name = str(proj.get("profile", {}).get("name") or pid)

    if opponent_mod_id:
        opp_proj = load_project_json(opponent_mod_id)
        opp_is_van = opp_proj.get("project_kind") == "vanilla_mod" and opp_proj.get("vanilla_slot") is not None
        opp_slot = int(opp_proj["vanilla_slot"]) if opp_is_van else (1 if p1_slot == 3 else 3)
        if opp_slot == p1_slot:
            raise ValueError(f"P1 ({pid}) 与 P2 对手 Mod ({opponent_mod_id}) 槽位冲突 (slot={p1_slot})")
        p2_name = str(opp_proj.get("profile", {}).get("name") or opponent_mod_id)
    elif opponent_slot is None:
        opp_slot = 1 if p1_slot == 3 else 3
        p2_name = ROM_FIGHTER_SLOTS[opp_slot]["name_zh"]
    else:
        opp_slot = max(0, min(10, int(opponent_slot)))
        p2_name = ROM_FIGHTER_SLOTS[opp_slot]["name_zh"]
    p2_rom_idx = ROM_FIGHTER_SLOTS[opp_slot]["rom_idx"]

    raw_scenarios = scenarios if (isinstance(scenarios, list) and len(scenarios) > 0) else build_default_scenarios(proj)
    compiled_scenarios: list[dict[str, Any]] = []
    skills_map = proj.get("skills") or {}
    for idx, sc in enumerate(raw_scenarios[:12]):
        sname = str(sc.get("name") or f"scene_{idx + 1}")
        sk_key = sname[6:] if sname.startswith("skill_") else ""
        sk_info = skills_map.get(sk_key) if sk_key in skills_map else None
        title = str(sc.get("title") or (f"{p1_name} · {sk_info.get('name', sname)}" if sk_info else f"{p1_name} · {sname}"))
        subtitle = str(sc.get("subtitle") or (sk_info.get("input", "") if sk_info else f"VS {p2_name}"))
        compiled_scenarios.append({
            "name": sname,
            "title": title,
            "subtitle": subtitle,
            "dist": max(48, min(260, int(sc.get("distance", 160)))),
            "p1_hp": max(1, min(223, int(sc.get("p1_hp", 223)))),
            "p1_sp": max(0, min(223, int(sc.get("p1_sp", 223)))),
            "p2_hp": max(1, min(223, int(sc.get("p2_hp", 223)))),
            "p2_sp": max(0, min(223, int(sc.get("p2_sp", 223)))),
            "obs": max(24, min(480, int(sc.get("observe_frames", 90)))),
            "p1_delay": max(0, min(180, int(sc.get("p1_delay", 0)))),
            "p2_delay": max(0, min(180, int(sc.get("p2_delay", 0)))),
            "trig_dist": int(sc["p1_trigger_on_p2_proj_dist"]) if sc.get("p1_trigger_on_p2_proj_dist") is not None else -1,
            "p1_seq": compile_input_macro(sc.get("p1_input"), facing_left=False),
            "p2_seq": compile_input_macro(sc.get("p2_input"), facing_left=True),
        })

    if out_path is not None:
        out_mp4 = Path(out_path).resolve()
    else:
        suffix = f"_vs_{opponent_mod_id}" if opponent_mod_id else ""
        out_mp4 = (project_dir(pid) / "build" / f"{pid}{suffix}_showcase.mp4").resolve()

    with tempfile.TemporaryDirectory(prefix=f"yyh_rec_{pid}_") as td:
        stage_dir = Path(td)
        pkg1 = stage_dir / f"{pid}.yyhchar"
        pkg1.write_bytes(export_yyhchar_bytes(pid))
        patch_path = stage_dir / f"{pid}.yyhpatch"
        if opponent_mod_id:
            pkg2 = stage_dir / f"{opponent_mod_id}.yyhchar"
            pkg2.write_bytes(export_yyhchar_bytes(opponent_mod_id))
            _, patch_rep = build_multi_mod_runtime_patch(
                [(p1_slot, pkg1), (opp_slot, pkg2)],
                out_patch_path=patch_path,
                base_rom_path=rom_info["path"],
            )
        else:
            _, patch_rep = build_runtime_mod_patch_from_yyhchar(
                pkg1,
                out_patch_path=patch_path,
                base_rom_path=rom_info["path"],
            )

        job_file = stage_dir / "job.json"
        res_file = stage_dir / "res.json"
        job_file.write_text(json.dumps({
            "official_rom_path": rom_info["path"],
            "patch_path": str(patch_path),
            "p1_rom_idx": p1_rom_idx,
            "p2_rom_idx": p2_rom_idx,
            "stage_id": int(stage_id),
            "scale": int(scale),
            "show_banner": bool(show_banner),
            "draw_hitboxes": bool(draw_hitboxes),
            "out_mp4": str(out_mp4),
            "scenarios": compiled_scenarios,
        }, ensure_ascii=False), encoding="utf-8")

        proc = subprocess.run(
            [sys.executable, "-m", "character_studio.video_recorder", str(job_file), str(res_file)],
            cwd=str(REPO_DIR),
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
        if proc.returncode != 0 or not res_file.exists():
            raise RuntimeError(f"原生核录屏子进程失败 (rc={proc.returncode}): {proc.stderr[-500:] or proc.stdout[-500:]}")
        res = json.loads(res_file.read_text(encoding="utf-8"))
        res["project_id"] = pid
        res["opponent_mod_id"] = opponent_mod_id
        res["expanded_4mb"] = bool(patch_rep.get("expanded_4mb", False))
        res["zero_rom_modified_on_disk"] = True
        return res


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: python -m character_studio.video_recorder <job.json> <res.json>")
    job_data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    result = _run_worker_payload(job_data)
    Path(sys.argv[2]).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
