# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""100% Compliant Runtime Mod Soft-Patcher & Official Verified ROM Gatekeeper.

Zero Modified ROMs on Disk Policy:
  - Players MUST supply their own verified official Mega Drive ROM (strict CRC32 check).
  - The official ROM is NEVER modified and NEVER saved as a modified `.md` file anywhere on disk.
  - Community Mods are distributed strictly as copyright-free `.yyhchar` packages (100% original PNGs,
    JSON metadata/hitboxes/skills, and WAV audio — ZERO copyrighted ROM bytes).
  - At launch / playtest time, this module reads the player's verified official ROM read-only in memory
    and generates a compact ephemeral `.yyhpatch` binary delta (Magic "YYHP"), which `yyh_hd.dll` (C11)
    and BizHawk Lua (`MD CART` domain) apply strictly IN VOLATILE RAM!
"""
from __future__ import annotations

import io
import json
import os
import struct
import tempfile
import time
import zipfile
import zlib
from pathlib import Path
from typing import Any

import numpy as np

from .fx_builder import FX_SPEC_BY_KEY, build_character_fx_tables_and_bank
from .m68k_parametric import (
    ADDR_MOD_CMD_AIR,
    ADDR_MOD_CMD_DETECT,
    ADDR_MOD_CMD_GROUND,
    ANIM_TABLE_ADDR,
    CMD_ENGINE_BASE,
    DISPATCH_BASE,
    ENGINE_BASE,
    FX_ANIM_ADDR,
    FX_BANK_ADDR,
    FX_HBOX_ADDR,
    FX_META_ADDR,
    HBOX_TABLE_ADDR,
    META_TABLE_ADDR,
    VOICE_BANK_ADDR,
    assemble_custom_command_engine,
    assemble_multi_mod_dispatcher,
    assemble_parametric_m68k_engine,
    detect_skill_command_conflicts,
    get_mod_arena,
    normalize_skills_commands,
)
from .md_vdp import (
    CANVAS_H,
    CANVAS_W,
    MAX_BANK_TILES,
    MAX_TILES_HARD,
    analyze_frame_vdp,
    encode_col_major_4bpp,
    encode_cram_palette,
    pack_frame_to_treasure_vdp,
    render_kanji_nameplate_32x16,
    rgba_to_indexed_exact_or_nearest,
    snap_palette,
)
from .project_io import (
    DEFAULT_P1_PALETTE,
    REPO_DIR,
    export_yyhchar_bytes,
    load_all_custom_fx_frames,
    load_frame_npy,
    load_project_json,
    project_dir,
    project_voice_slot_specs,
    sanitize_project_id,
)
from .treasure_tables import build_anim_table_bytes, serialize_fighter_hitbox_table
from .voice_bank import VOICE_SLOTS, compile_custom_voice_subset, compile_project_voice_bank, default_voices_config

TILE_BANK_ADDR = 0x00140000
SLOT3_TBL90_ADDR = 0x0001255A
MAX_EXPANDED_ROM_SIZE = 0x00400000  # 4 MB native Mega Drive flat cartridge limit (volatile RAM only!)
YYHP_MAGIC = b"YYHP"
YYHP_VERSION = 1

# Verified 11-slot Fighter ROM Descriptor Table (100% byte-identical across JP 71CEAC6F & BR FE3FB8EE!)
# `slot` 0..10 maps 1-to-1 to:
#   - `rom_idx` = slot + 1 (1..11, written to $FFA100..$FFA103)
#   - `ram_char_id` = 14 + slot * 2 (14..34 == char_id 0x000E..0x0022 == tile_bank >> 16)
ROM_FIGHTER_SLOTS: dict[int, dict[str, Any]] = {
    0: {
        "slot": 0, "rom_idx": 1, "ram_char_id": 14, "char_id": 0x000E, "name_zh": "幻海", "name_en": "Genkai",
        "init_addr": 0x012748, "bank_addr": 0x0E0000,
        "orig_meta": 0x0BBA4A, "meta_refs": (0x00D31A, 0x01274A, 0x012AA8),
        "orig_anim": 0x0BCAAA, "orig_hbox": 0x0BDCAA, "orig_tbl90": 0x012500,
        "pal_addr": 0x0BE8BA, "portrait_addr": 0x260000, "kanji_addr": 0x255EE0,
        "cmd_det": 0x015F4A, "cmd_det_exp": "22 7C 00 00 00 06",
        "cmd_gnd": 0x016228, "cmd_gnd_exp": "0C 2D 00 06 00 6B",
        "cmd_air": 0x016318, "cmd_air_exp": "0C 2D 00 01 00 6B",
        "voice_codes": tuple(range(0x23, 0x2D)),
    },
    1: {
        "slot": 1, "rom_idx": 2, "ram_char_id": 16, "char_id": 0x0010, "name_zh": "藏马", "name_en": "Kurama",
        "init_addr": 0x012792, "bank_addr": 0x100000,
        "orig_meta": 0x0BE93A, "meta_refs": (0x00D31E, 0x012794),
        "orig_anim": 0x0BF75A, "orig_hbox": 0x0C04CA, "orig_tbl90": 0x01251E,
        "pal_addr": 0x0C0E5A, "portrait_addr": 0x260200, "kanji_addr": 0x255FE0,
        "cmd_det": 0x01637E, "cmd_det_exp": "22 7C 00 00 00 06",
        "cmd_gnd": 0x0165B6, "cmd_gnd_exp": "0C 2D 00 06 00 6B",
        "cmd_air": 0x01668C, "cmd_air_exp": "4E 75 4E 75 4E 75",
        "voice_codes": tuple(range(0x16, 0x1D)),
    },
    2: {
        "slot": 2, "rom_idx": 3, "ram_char_id": 18, "char_id": 0x0012, "name_zh": "桑原", "name_en": "Kuwabara",
        "init_addr": 0x0127DC, "bank_addr": 0x120000,
        "orig_meta": 0x0C0EDA, "meta_refs": (0x00D322, 0x0127DE),
        "orig_anim": 0x0C229A, "orig_hbox": 0x0C31DA, "orig_tbl90": 0x01253C,
        "pal_addr": 0x0C3E4A, "portrait_addr": 0x260400, "kanji_addr": 0x2560E0,
        "cmd_det": 0x016694, "cmd_det_exp": "22 7C 00 00 00 06",
        "cmd_gnd": 0x0168CC, "cmd_gnd_exp": "0C 2D 00 06 00 6B",
        "cmd_air": 0x0169B0, "cmd_air_exp": "0C 2D 00 01 00 6B",
        "voice_codes": tuple(range(0x0E, 0x16)),
    },
    3: {
        "slot": 3, "rom_idx": 4, "ram_char_id": 20, "char_id": 0x0014, "name_zh": "浦饭幽助", "name_en": "Yusuke",
        "init_addr": 0x012826, "bank_addr": 0x140000,
        "orig_meta": 0x0C3ECA, "meta_refs": (0x00618C, 0x00D326, 0x00D346, 0x012828),
        "orig_anim": 0x0C4EEA, "orig_hbox": 0x0C5DAA, "orig_tbl90": 0x01255A,
        "pal_addr": 0x0C695A, "portrait_addr": 0x260600, "kanji_addr": 0x2561E0,
        "cmd_det": 0x0169C0, "cmd_det_exp": "22 7C 00 00 00 06",
        "cmd_gnd": 0x016BF8, "cmd_gnd_exp": "0C 2D 00 06 00 6B",
        "cmd_air": 0x016CC2, "cmd_air_exp": "0C 2D 00 04 00 6B",
        "voice_codes": tuple(range(0x06, 0x0E)),
    },
    4: {
        "slot": 4, "rom_idx": 5, "ram_char_id": 22, "char_id": 0x0016, "name_zh": "飞影", "name_en": "Hiei",
        "init_addr": 0x012870, "bank_addr": 0x160000,
        "orig_meta": 0x0C69DA, "meta_refs": (0x00D32A, 0x012872),
        "orig_anim": 0x0C7C9A, "orig_hbox": 0x0C8BEA, "orig_tbl90": 0x012578,
        "pal_addr": 0x0C972A, "portrait_addr": 0x260800, "kanji_addr": 0x2562E0,
        "cmd_det": 0x016D06, "cmd_det_exp": "22 7C 00 00 00 06",
        "cmd_gnd": 0x016F3E, "cmd_gnd_exp": "0C 2D 00 06 00 6B",
        "cmd_air": 0x016FCC, "cmd_air_exp": "0C 2D 00 03 00 6B",
        "voice_codes": tuple(range(0x1D, 0x23)),
    },
    5: {
        "slot": 5, "rom_idx": 6, "ram_char_id": 24, "char_id": 0x0018, "name_zh": "仙水", "name_en": "Sensui",
        "init_addr": 0x0128BA, "bank_addr": 0x180000,
        "orig_meta": 0x0C97AA, "meta_refs": (0x00D32E, 0x0128BC),
        "orig_anim": 0x0CA6DA, "orig_hbox": 0x0CB38A, "orig_tbl90": 0x0125B4,
        "pal_addr": 0x0CBD3A, "portrait_addr": 0x260A00, "kanji_addr": 0x2563E0,
        "cmd_det": 0x016FEE, "cmd_det_exp": "22 7C 00 00 00 06",
        "cmd_gnd": 0x017214, "cmd_gnd_exp": "0C 2D 00 06 00 6B",
        "cmd_air": 0x0172C4, "cmd_air_exp": "0C 2D 00 04 00 6B",
        "voice_codes": tuple(range(0x34, 0x3B)),
    },
    6: {
        "slot": 6, "rom_idx": 7, "ram_char_id": 26, "char_id": 0x001A, "name_zh": "阵", "name_en": "Jin",
        "init_addr": 0x012904, "bank_addr": 0x1A0000,
        "orig_meta": 0x0CBDBA, "meta_refs": (0x00D332, 0x012906),
        "orig_anim": 0x0CCC7A, "orig_hbox": 0x0CDEFA, "orig_tbl90": 0x0125D2,
        "pal_addr": 0x0CE90A, "portrait_addr": 0x260C00, "kanji_addr": 0x2564E0,
        "cmd_det": 0x01730C, "cmd_det_exp": "22 7C 00 00 00 06",
        "cmd_gnd": 0x017654, "cmd_gnd_exp": "0C 2D 00 06 00 6B",
        "cmd_air": 0x0176BE, "cmd_air_exp": "0C 2D 00 01 00 6B",
        "voice_codes": tuple(range(0x50, 0x58)),
    },
    7: {
        "slot": 7, "rom_idx": 8, "ram_char_id": 28, "char_id": 0x001C, "name_zh": "树", "name_en": "Itsuki",
        "init_addr": 0x01294E, "bank_addr": 0x1C0000,
        "orig_meta": 0x0CE98A, "meta_refs": (0x00D336, 0x012950),
        "orig_anim": 0x0CF99A, "orig_hbox": 0x0D069A, "orig_tbl90": 0x0125F0,
        "pal_addr": 0x0D0FCA, "portrait_addr": 0x260E00, "kanji_addr": 0x2565E0,
        "cmd_det": 0x017722, "cmd_det_exp": "22 7C 00 00 00 06",
        "cmd_gnd": 0x017960, "cmd_gnd_exp": "0C 2D 00 06 00 6B",
        "cmd_air": 0x017A08, "cmd_air_exp": "0C 2D 00 01 00 6B",
        "voice_codes": tuple(range(0x4B, 0x50)),
    },
    8: {
        "slot": 8, "rom_idx": 9, "ram_char_id": 30, "char_id": 0x001E, "name_zh": "户愚吕兄", "name_en": "Elder Toguro",
        "init_addr": 0x012998, "bank_addr": 0x1E0000,
        "orig_meta": 0x0D104A, "meta_refs": (0x00D33A, 0x01299A, 0x0147DA),
        "orig_anim": 0x0D1E5A, "orig_hbox": 0x0D2C6A, "orig_tbl90": 0x01260E,
        "pal_addr": 0x0D363A, "portrait_addr": 0x261000, "kanji_addr": 0x2566E0,
        "cmd_det": 0x017A5C, "cmd_det_exp": "22 7C 00 00 00 06",
        "cmd_gnd": 0x017C94, "cmd_gnd_exp": "0C 2D 00 06 00 6B",
        "cmd_air": 0x017D5E, "cmd_air_exp": "0C 2D 00 03 00 6B",
        "voice_codes": tuple(range(0x2D, 0x34)),
    },
    9: {
        "slot": 9, "rom_idx": 10, "ram_char_id": 32, "char_id": 0x0020, "name_zh": "酎", "name_en": "Chu",
        "init_addr": 0x0129E2, "bank_addr": 0x200000,
        "orig_meta": 0x0D36BA, "meta_refs": (0x00D33E, 0x0129E4),
        "orig_anim": 0x0D4A9A, "orig_hbox": 0x0D59FA, "orig_tbl90": 0x01262C,
        "pal_addr": 0x0D63BA, "portrait_addr": 0x261200, "kanji_addr": 0x2567E0,
        "cmd_det": 0x017D80, "cmd_det_exp": "22 7C 00 00 00 06",
        "cmd_gnd": 0x017FCA, "cmd_gnd_exp": "0C 2D 00 06 00 6B",
        "cmd_air": 0x018092, "cmd_air_exp": "0C 2D 00 01 00 6B",
        "voice_codes": tuple(range(0x3B, 0x42)),
    },
    10: {
        "slot": 10, "rom_idx": 11, "ram_char_id": 34, "char_id": 0x0022, "name_zh": "户愚吕弟", "name_en": "Toguro",
        "init_addr": 0x012A2C, "bank_addr": 0x220000,
        "orig_meta": 0x0D643A, "meta_refs": (0x00D342, 0x012A2E),
        "orig_anim": 0x0D777A, "orig_hbox": 0x0D85AA, "orig_tbl90": 0x01264A,
        "pal_addr": 0x0D8E9A, "portrait_addr": 0x261400, "kanji_addr": 0x2568E0,
        "cmd_det": 0x0180F6, "cmd_det_exp": "22 7C 00 00 00 06",
        "cmd_gnd": 0x0183B0, "cmd_gnd_exp": "0C 2D 00 06 00 6B",
        "cmd_air": 0x018420, "cmd_air_exp": "0C 2D 00 02 00 6B",
        "voice_codes": tuple(range(0x42, 0x4B)),
    },
}

# Preferred dynamic borrow order: spotless non-protagonist slots (zero engine hardcoding!) first;
# Sensui (5) & Toguro (10) near end; Yusuke (3) DEAD LAST so Yusuke is NEVER displaced!
PREFERRED_BORROW_SLOTS: tuple[int, ...] = (7, 9, 6, 4, 1, 2, 8, 0, 5, 10, 3)

# 4 dedicated 2-char (32x16, 256B) unused-in-battle-HUD kanji slots in JP font (0x24B9E0 + glyph*0x80)
# Battle HUD never draws 幽助(0x152), 和真(0x156), 妖狐(0x15A), 冨樫(0x170), so borrowed slots get clean
# 2-char custom nameplates without ever touching Yusuke(浦飯), Hiei(飛影), Kurama(蔵馬), Kuwabara(桑原), etc.!
_BORROWED_KANJI_SLOTS_JP: tuple[tuple[int, int, int], ...] = (
    (0x0152, 0x0153, 0x2562E0),
    (0x0156, 0x0157, 0x2564E0),
    (0x015A, 0x015B, 0x2566E0),
    (0x0170, 0x0171, 0x2571E0),
)
HUD_NAME_TABLE_ADDR = 0x0109F6
HUD_FONT_BASE_ADDR = 0x24B9E0
MASTER_CRAM_LINE2_IDX3 = 0x0027FFAE  # CRAM Line 2 (3P) colors 3,4,5 -> standardize to RED/ORANGE/GOLD
MASTER_CRAM_LINE3_IDX3 = 0x0027FFCE  # CRAM Line 3 (2P) colors 3,4,5 -> standardize to RED/ORANGE/GOLD
STD_FIRE_CRAM_345 = bytes.fromhex("000E008E02EE")  # Matches Line 1 (1P) 0x0027FF8E exact HUD fire colors!
# Clean per-voice-slot Z80 descriptor tails (matching Slot 3 priority/volume with slot 5 normalized to 0x80)
_VOICE_DESC_TAILS: tuple[bytes, ...] = (
    b"\x14\x01\x80\x00",  # 0: light effort
    b"\x14\x01\x80\x00",  # 1: heavy effort
    b"\x14\xC1\x80\x00",  # 2: projectile / air
    b"\x14\xC1\x80\x00",  # 3: sky / AoE
    b"\x14\xC1\x80\x00",  # 4: rush / DP
    b"\x14\xC1\x80\x00",  # 5: blink / assault
    b"\x14\xC1\xC0\x00",  # 6: super burst
    b"\x14\xC1\xC0\x00",  # 7: heal / win
)

_DEFAULT_CHAR_MODS_DIR = REPO_DIR / "char_mods"
CHAR_MODS_DIR = _DEFAULT_CHAR_MODS_DIR
_DEFAULT_USER_SETTINGS_PATH = REPO_DIR / "user_settings.json"
USER_SETTINGS_PATH = _DEFAULT_USER_SETTINGS_PATH


def get_char_mods_dir() -> Path:
    if CHAR_MODS_DIR != _DEFAULT_CHAR_MODS_DIR:
        return Path(CHAR_MODS_DIR)
    env_p = os.environ.get("YYH_CHAR_MODS_DIR", "").strip()
    if env_p:
        return Path(env_p)
    return _DEFAULT_CHAR_MODS_DIR


def get_user_settings_path() -> Path:
    if USER_SETTINGS_PATH != _DEFAULT_USER_SETTINGS_PATH:
        return Path(USER_SETTINGS_PATH)
    env_p = os.environ.get("YYH_USER_SETTINGS_PATH", "").strip()
    if env_p:
        return Path(env_p)
    return _DEFAULT_USER_SETTINGS_PATH


def _write_user_settings_atomic(settings_path: Path, cfg: dict[str, Any]) -> None:
    from .storage_core import atomic_write_json
    atomic_write_json(settings_path, cfg, indent=2)

# Strict whitelist of official / verified base ROMs allowed for runtime Mod soft-patching
VERIFIED_OFFICIAL_ROMS: dict[str, dict[str, str]] = {
    "71CEAC6F": {
        "region": "JP",
        "label_zh": "日版官方原版《幽游白书：魔强统一战》",
        "label_en": "Official Japan ROM (Yu Yu Hakusho: Makyou Toitsusen)",
    },
    "FE3FB8EE": {
        "region": "BR",
        "label_zh": "巴西官方版《Yu Yu Hakusho: Sunset Fighters》",
        "label_en": "Official Brazil ROM (Sunset Fighters)",
    },
    "3AFFA6CC": {
        "region": "CN",
        "label_zh": "认证简体中文版（官方原版内核校验通过）",
        "label_en": "Verified Simplified Chinese Edition (Official Kernel)",
    },
}


def _deinterleave_smd(raw: bytes) -> bytes:
    body = raw[512:]
    out = bytearray(len(body))
    for i in range(0, len(body), 16384):
        blk = body[i : i + 16384]
        if len(blk) < 16384:
            out[i : i + len(blk)] = blk
            break
        out[i + 1 : i + 16384 : 2] = blk[:8192]
        out[i : i + 16384 : 2] = blk[8192:]
    return bytes(out)


def _load_linear_rom_bytes(path: Path) -> tuple[bytes, str]:
    raw = path.read_bytes()
    is_smd = (len(raw) % 16384 == 512) and (b"SEGA" not in raw[0x100:0x120])
    data = _deinterleave_smd(raw) if is_smd else raw
    crc32 = f"{zlib.crc32(data) & 0xFFFFFFFF:08X}"
    return data, crc32


def verify_official_rom(custom_path: str | Path | None = None) -> dict[str, Any]:
    """Locate and strictly verify a player-supplied Official Mega Drive ROM against CRC32 whitelist.
    Never modifies the ROM file; refuses any unverified / modified ROM!
    """
    candidates: list[Path] = []
    if custom_path:
        p = Path(custom_path)
        if not p.is_absolute():
            p = REPO_DIR / p
        candidates.append(p)
    else:
        us = get_user_settings_path()
        if us.exists():
            try:
                d = json.loads(us.read_text(encoding="utf-8"))
                rp = d.get("rom_path") or d.get("last_rom")
                if rp:
                    p = Path(rp)
                    if not p.is_absolute():
                        p = REPO_DIR / p
                    candidates.append(p)
            except Exception:
                pass
        roms_dir = REPO_DIR / "roms"
        if roms_dir.exists():
            for ext in ("*.md", "*.bin", "*.gen", "*.smd"):
                candidates.extend(sorted(roms_dir.glob(ext)))

    seen: set[Path] = set()
    rejected: list[str] = []
    for cand in candidates:
        try:
            rp = cand.resolve()
        except Exception:
            continue
        if rp in seen or not rp.is_file():
            continue
        seen.add(rp)
        try:
            data, crc32 = _load_linear_rom_bytes(rp)
        except Exception:
            continue
        if crc32 in VERIFIED_OFFICIAL_ROMS:
            info = VERIFIED_OFFICIAL_ROMS[crc32]
            return {
                "ok": True,
                "path": str(rp),
                "name": rp.name,
                "crc32": crc32,
                "region": info["region"],
                "label": info["label_zh"],
                "label_en": info["label_en"],
                "size": len(data),
                "bytes": data,
            }
        rejected.append(f"{rp.name} (CRC32={crc32})")

    detail = f"（已扫描但未通过官方签名校验的文件：{', '.join(rejected[:4])}）" if rejected else ""
    raise ValueError(
        "未检测到已认证的官方原版《幽游白书：魔强统一战》ROM！"
        "为保证合规，角色 Mod 仅支持在玩家自备的已认证官方原版 ROM（日版 71CEAC6F / 巴西官方 FE3FB8EE / 认证中文 3AFFA6CC）上运行内存软补丁。"
        f"请先在主启动器导入官方 ROM。{detail}"
    )


def get_official_rom_status(custom_path: str | Path | None = None) -> dict[str, Any]:
    """Non-throwing official ROM verification status for UI & Agent API."""
    try:
        r = verify_official_rom(custom_path)
        return {k: v for k, v in r.items() if k != "bytes"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def _serialize_yyhpatch(expected_crc32_hex: str, chunks: list[tuple[int, bytes]]) -> bytes:
    """Serialize pure runtime delta chunks into compact `YYHP` binary patch (0 bytes of original ROM!)."""
    crc_int = int(expected_crc32_hex, 16) & 0xFFFFFFFF
    out = bytearray()
    out.extend(struct.pack("<4sIII", YYHP_MAGIC, YYHP_VERSION, crc_int, len(chunks)))
    for off, payload in chunks:
        out.extend(struct.pack("<II", off & 0xFFFFFFFF, len(payload) & 0xFFFFFFFF))
        out.extend(payload)
    return bytes(out)


def allocate_free_voice_codes(
    mod_slots: list[int],
    used_vanilla_slots: set[int] | None = None,
) -> list[list[int]]:
    """Allocate 8 disjoint Z80 voice codes in `0x06..0x57` per active Mod without touching any used vanilla fighter!

    Single-Mod on Slot 3 preserves exact legacy `0x06..0x0D` for 100% backward compatibility.
    In any 1..4 player match, >= 7 vanilla fighters are unused (>= 52 free codes >> 32 max needed for 4 Mods).
    """
    n_mods = len(mod_slots)
    if n_mods == 0:
        return []
    used_van = set(used_vanilla_slots or set())
    if n_mods == 1 and mod_slots[0] == 3 and 3 not in used_van:
        return [list(range(0x06, 0x0E))]

    # Collect free voice codes from borrowed mod_slots first, then remaining unused non-vanilla slots
    pool: list[int] = []
    seen: set[int] = set()
    order: list[int] = list(mod_slots) + [s for s in PREFERRED_BORROW_SLOTS if s not in mod_slots]
    for s in order:
        if s in used_van:
            continue
        for vc in ROM_FIGHTER_SLOTS[s]["voice_codes"]:
            if vc not in seen:
                seen.add(vc)
                pool.append(vc)
    if len(pool) < n_mods * 8:
        raise ValueError(f"可用 Z80 语音槽不足: 需要 {n_mods * 8}，实际可用 {len(pool)}")
    return [pool[i * 8 : (i + 1) * 8] for i in range(n_mods)]


def _peek_mod_vanilla_slot(mod_id: str, mods_root: Path | None = None) -> int | None:
    """Inspect an installed `.yyhchar` ZIP in `char_mods/` and return its `vanilla_slot` (0..10) if it is a
    Vanilla Fighter Skill Mod (`project_kind == 'vanilla_mod'`), else `None` (original custom fighter)."""
    base = mods_root if mods_root is not None else CHAR_MODS_DIR
    clean = sanitize_project_id(mod_id)
    for cand in (base / f"{mod_id}.yyhchar", base / f"{clean}.yyhchar"):
        if cand.is_file():
            try:
                with zipfile.ZipFile(cand, "r") as zf:
                    if "character.json" in zf.namelist():
                        d = json.loads(zf.read("character.json").decode("utf-8"))
                        if d.get("project_kind") == "vanilla_mod" and d.get("vanilla_slot") is not None:
                            vs = int(d["vanilla_slot"])
                            if vs in ROM_FIGHTER_SLOTS:
                                return vs
            except Exception:
                return None
            return None
    return None


def allocate_match_slots(
    seat_specs: dict[int, str],
    *,
    preferred_order: tuple[int, ...] = PREFERRED_BORROW_SLOTS,
    mod_vanilla_slots: dict[str, int] | None = None,
    mods_root: Path | None = None,
) -> dict[str, Any]:
    """Dynamically map up to 4 seats containing vanilla fighters (`'14'..'34'`) AND/OR Character Mods (`'mod:<id>'`).

    Guarantees:
      - Vanilla Fighter Skill Mods (`project_kind == 'vanilla_mod'`) bind directly to their native `vanilla_slot` (0..10).
      - Original Character Mods dynamically borrow unused slots without ever overwriting picked vanilla fighters.
      - Mirror-matched Mods share ONE slot cleanly (P1/P2 palettes).
      - Up to 4 distinct Mods can fight simultaneously!
    """
    used_vanilla_slots: set[int] = set()
    mod_order: list[str] = []
    for _, spec in sorted(seat_specs.items()):
        s = str(spec or "").strip()
        if s.lower().startswith("mod:"):
            mid = s[4:].strip()
            if mid and mid not in mod_order:
                mod_order.append(mid)
        elif s.isdigit():
            cid = int(s)
            if 14 <= cid <= 34 and (cid % 2 == 0):
                used_vanilla_slots.add((cid - 14) // 2)

    if len(mod_order) > 4:
        raise ValueError(f"单场最多同时挂载 4 个不同角色 Mod（当前请求 {len(mod_order)} 个）")

    # Resolve pinned native slots for any Vanilla Fighter Skill Mods first
    pinned: dict[str, int] = {}
    for mid in mod_order:
        vs = None
        if mod_vanilla_slots is not None and mid in mod_vanilla_slots:
            vs = int(mod_vanilla_slots[mid])
        else:
            vs = _peek_mod_vanilla_slot(mid, mods_root=mods_root)
        if vs is not None:
            if vs in used_vanilla_slots:
                nm = ROM_FIGHTER_SLOTS[vs]["name_zh"]
                raise ValueError(
                    f"槽位冲突：原版技能 Mod「{mid}」绑定在原版「{nm}」槽位上，不能在同一局中同时选择原版「{nm}」与该技能 Mod（可改选其他对手，或双方均选该 Mod 进行镜像对战）。"
                )
            if vs in pinned.values():
                nm = ROM_FIGHTER_SLOTS[vs]["name_zh"]
                raise ValueError(f"槽位冲突：同一局不能同时挂载两个修改同一原版角色「{nm}」的不同技能 Mod。")
            pinned[mid] = vs

    mod_to_slot: dict[str, int] = dict(pinned)
    used_all = set(used_vanilla_slots) | set(pinned.values())
    for mid in mod_order:
        if mid in mod_to_slot:
            continue
        chosen = None
        for cand in preferred_order:
            if cand not in used_all:
                chosen = cand
                break
        if chosen is None:
            raise ValueError("无空闲角色槽位可挂载更多角色 Mod")
        mod_to_slot[mid] = chosen
        used_all.add(chosen)

    seat_rom_idx: dict[int, int] = {}
    seat_char_mods: dict[str, dict[str, Any]] = {}
    for seat, spec in sorted(seat_specs.items()):
        s = str(spec or "").strip()
        if s.lower().startswith("mod:"):
            mid = s[4:].strip()
            sl = mod_to_slot[mid]
            seat_rom_idx[seat] = ROM_FIGHTER_SLOTS[sl]["rom_idx"]
            seat_char_mods[str(seat)] = {"mod_id": mid, "slot": sl, "rom_idx": ROM_FIGHTER_SLOTS[sl]["rom_idx"]}
        elif s.isdigit():
            cid = int(s)
            if 14 <= cid <= 34 and (cid % 2 == 0):
                seat_rom_idx[seat] = (cid - 12) // 2
            else:
                seat_rom_idx[seat] = 0
        else:
            seat_rom_idx[seat] = 0

    return {
        "seat_rom_idx": seat_rom_idx,
        "used_vanilla_slots": used_vanilla_slots,
        "mod_to_slot": mod_to_slot,
        "slot_to_mod": {sl: mid for mid, sl in mod_to_slot.items()},
        "seat_char_mods": seat_char_mods,
    }


def _build_vcode_to_b4_map(orig_rom: bytes) -> dict[int, int]:
    """Read Treasure's native `b4 -> vcode` voice lookup table @ `0x0218D8` (128 bytes)."""
    out: dict[int, int] = {}
    for b4_idx in range(1, 128):
        vc = orig_rom[0x0218D8 + b4_idx]
        if vc and vc not in out:
            out[vc] = b4_idx
    return out


def _compile_vanilla_skill_mod_into_slot(
    *,
    orig_rom: bytes,
    base_rom_path: str | Path | None,
    target_slot: int,
    mod_idx: int,
    mod_id: str,
    data: dict[str, Any],
    voices_dir: Path | None,
    prebuilt_voice_bank: bytes | None,
    custom_fx_frames: dict[str, np.ndarray] | None,
    voice_codes: list[int],
    max_rom_limit: int,
) -> tuple[list[tuple[int, bytes]], dict[str, int] | None, dict[str, Any]]:
    """Compile ONE zero-asset Vanilla Fighter Skill/Balance Mod onto its native official ROM slot (0..10).

    Compliance & Fidelity:
      - Keeps 100% of the fighter's native sprites (`bank_addr`), Meta-Sprite table (`orig_meta`),
        HUD portrait, HUD kanji nameplate, and native Z80 voices directly from the player's official ROM.
      - Relocates edited Animation Table, Hitbox Table, and 30-byte Physics (`tbl90`) into `arena`.
      - Supports 3 skill modes (`vanilla_skill_mode`):
          * `vanilla` : Pure balance / frame / hitbox / physics / palette mod (ZERO command/state hooks!)
          * `hybrid`  : Keep ALL native specials intact + overlay enabled modular skills via isolated WRAM!
          * `replace` : Full 7-slot modular skill replacement using the fighter's native sprites & voices!
    """
    from .treasure_tables import parse_animation_table
    from .vanilla_decoder import (
        get_vanilla_fighter_bundle,
        pad_native_voice_codes_to_8,
        serialize_fighter_tbl90,
    )

    vslot = int(data.get("vanilla_slot", target_slot))
    if vslot not in ROM_FIGHTER_SLOTS:
        raise ValueError(f"无效的原版角色槽位 vanilla_slot={vslot} (须在 0..10 之间)")
    if target_slot != vslot:
        target_slot = vslot

    sinfo = ROM_FIGHTER_SLOTS[target_slot]
    arena = get_mod_arena(mod_idx)
    skill_mode = str(data.get("vanilla_skill_mode") or "hybrid").strip().lower()
    if skill_mode not in ("vanilla", "hybrid", "replace"):
        skill_mode = "hybrid"

    warnings: list[str] = []
    chunks: list[tuple[int, bytes]] = []

    def add_chunk(addr: int, payload: bytes) -> None:
        assert 0 <= addr and addr + len(payload) <= max_rom_limit, f"Patch chunk OOB: 0x{addr:06X}+{len(payload)} > 0x{max_rom_limit:X}"
        chunks.append((addr, payload))

    def add_verified_hook(addr: int, expected_hex: str, new_bytes: bytes, desc: str) -> None:
        exp = bytes.fromhex(expected_hex)
        act = orig_rom[addr : addr + len(exp)]
        if act != exp:
            raise ValueError(f"官方 ROM 钩子位点校验失败 @ 0x{addr:06X} ({desc}): got {act.hex()}, expected {exp.hex()}")
        assert len(new_bytes) == len(exp)
        add_chunk(addr, new_bytes)

    init_addr = sinfo["init_addr"]

    # 1. Optional 4P CRAM Palettes @ slot's palette table (128 B)
    pals = data.get("palettes") or {}
    if pals.get("p1"):
        p1 = snap_palette(pals["p1"])
        pal_block = b"".join(encode_cram_palette(snap_palette(pals.get(k, p1))) for k in ("p1", "p2", "p3", "p4"))
        if pal_block != orig_rom[sinfo["pal_addr"] : sinfo["pal_addr"] + 128]:
            add_chunk(sinfo["pal_addr"], pal_block)

    # 2. Relocated Editable Hitbox Table @ arena['hbox'] (ONLY relocate when edited vs official ROM!)
    from .treasure_tables import parse_fighter_hitbox_table

    hitboxes = data.get("hitboxes") or []
    orig_hitboxes = parse_fighter_hitbox_table(orig_rom, base=sinfo["orig_hbox"], end=sinfo["pal_addr"])
    hbox_bytes = b""
    max_hb_slot = max(180, len(hitboxes) - 1) if hitboxes else 190
    if hitboxes and hitboxes != orig_hitboxes:
        hbox_bytes = serialize_fighter_hitbox_table(hitboxes, max_bytes=0x2000)
        add_chunk(arena["hbox"], hbox_bytes)
        add_verified_hook(
            init_addr + 0x1A,
            struct.pack(">I", sinfo["orig_hbox"]).hex(),
            struct.pack(">I", arena["hbox"]),
            f"Vanilla Slot {target_slot} Hitbox ptr @ 0x{init_addr + 0x1A:06X}",
        )

    # 3. Relocated Editable Animation Table @ arena['anim'] (diff-only append to save space inside 12KB!)
    skills = normalize_skills_commands(data.get("skills", {}))
    orig_anims = parse_animation_table(orig_rom, base=sinfo["orig_anim"], end=sinfo["orig_hbox"])["anims"]
    all_anims = dict(data.get("animations") or {})

    enabled_skills = [k for k, sk in skills.items() if isinstance(sk, dict) and sk.get("enabled", True)]
    use_custom_skills = (skill_mode == "replace") or (skill_mode == "hybrid" and len(enabled_skills) > 0)

    edited_anims: dict[str, list[dict[str, Any]]] = {}
    for aid_s, flist in all_anims.items():
        if not isinstance(flist, list) or not flist:
            continue
        if orig_anims.get(aid_s) != flist:
            edited_anims[aid_s] = flist

    if use_custom_skills:
        bound_aids = {
            str(int(sk["anim_id"]))
            for sk in skills.values()
            if isinstance(sk, dict) and sk.get("enabled", True) and "anim_id" in sk
        }
        for baid in bound_aids:
            src_fl = edited_anims.get(baid) or all_anims.get(baid) or orig_anims.get(baid)
            if isinstance(src_fl, list) and any(int(fr.get("dur", 1)) == 255 for fr in src_fl):
                edited_anims[baid] = [
                    {**fr, "dur": (6 if int(fr.get("dur", 1)) == 255 else fr["dur"])}
                    for fr in src_fl
                ]

    anim_bytes = b""
    anim_addr_out = sinfo["orig_anim"]
    if edited_anims:
        anim_bytes = build_anim_table_bytes(
            orig_rom,
            edited_anims,
            base=sinfo["orig_anim"],
            end=sinfo["orig_hbox"],
            max_bytes=0x3000,
            max_hb_slot=max_hb_slot,
            voice_b4_remap=None,
        )
        add_chunk(arena["anim"], anim_bytes)
        add_verified_hook(
            init_addr + 0x12,
            struct.pack(">I", sinfo["orig_anim"]).hex(),
            struct.pack(">I", arena["anim"]),
            f"Vanilla Slot {target_slot} Anim ptr @ 0x{init_addr + 0x12:06X}",
        )
        anim_addr_out = arena["anim"]

    # 4. Relocated 30-byte Physics Table (`tbl90` @ arena['meta']), Dizzy Thresholds, & Weight
    physics = dict(data.get("physics") or {})
    tbl90_bytes = serialize_fighter_tbl90(physics, orig_rom, target_slot)
    if tbl90_bytes != orig_rom[sinfo["orig_tbl90"] : sinfo["orig_tbl90"] + 30]:
        add_chunk(arena["meta"], tbl90_bytes)
        add_verified_hook(
            init_addr + 0x22,
            struct.pack(">I", sinfo["orig_tbl90"]).hex(),
            struct.pack(">I", arena["meta"]),
            f"Vanilla Slot {target_slot} Physics tbl90 @ 0x{init_addr + 0x22:06X}",
        )

    dizzy = max(16, min(120, int(physics.get("dizzy_threshold", data.get("profile", {}).get("dizzy_threshold", 48)))))
    if struct.unpack_from(">H", orig_rom, init_addr + 0x36)[0] == 0x3B7C:
        add_chunk(init_addr + 0x38, struct.pack(">H", dizzy))
    if struct.unpack_from(">H", orig_rom, init_addr + 0x3C)[0] == 0x3B7C:
        add_chunk(init_addr + 0x3E, struct.pack(">H", dizzy))
    if "weight" in physics and struct.unpack_from(">H", orig_rom, init_addr + 0x42)[0] == 0x3B7C:
        wt = max(1, min(20, int(physics["weight"])))
        add_chunk(init_addr + 0x44, struct.pack(">H", wt))

    # 5. Optional Custom Z80 Voice Overrides (per-slot partial override! Untouched slots keep 100% authentic 1994 ROM voices!)
    vb_data: bytes | None = None
    slot_to_dir_idx: dict[int, int] = {}
    native_codes = list(sinfo["voice_codes"])
    if voices_dir is not None and voices_dir.exists() and any(voices_dir.glob("*.wav")):
        specs = project_voice_slot_specs(data)
        vb_sub, slot_to_dir_idx, _diags, trimmed_scale = compile_custom_voice_subset(
            voices_dir,
            specs,
            data.get("voices", default_voices_config()),
        )
        if trimmed_scale < 1.0:
            warnings.append(f"Z80 自定义语音总时长略超 32KB 上限，已按 {trimmed_scale:.2f}x 比例自动淡出裁切")
        if vb_sub:
            vb_data = vb_sub
    elif prebuilt_voice_bank:
        vb_data = prebuilt_voice_bank

    voice_patched = False
    voice_bank_bytes = 0
    skill_voice_codes = pad_native_voice_codes_to_8(target_slot)
    if vb_data and len(vb_data) <= 0x8000:
        add_chunk(arena["voice"], vb_data)
        bank_hi = (arena["voice"] >> 8) & 0xFFFF
        if slot_to_dir_idx:
            # Patch ONLY the specifically overridden native voice codes, keeping all untouched original ROM voices intact!
            for sl_idx, dir_idx in sorted(slot_to_dir_idx.items()):
                if 0 <= sl_idx < len(native_codes):
                    vc = int(native_codes[sl_idx])
                    desc_off = 0x0380A8 + (vc - 6) * 8
                    orig_tail = bytes(orig_rom[desc_off + 4 : desc_off + 8])
                    desc_bytes = struct.pack(">H", bank_hi) + struct.pack("<H", 0x8000 + dir_idx * 4) + orig_tail
                    add_chunk(desc_off, desc_bytes)
        else:
            # Legacy full 8-slot prebuilt_voice_bank fallback
            for vi in range(min(8, len(voice_codes))):
                vc = int(voice_codes[vi])
                desc_off = 0x0380A8 + (vc - 6) * 8
                desc_bytes = struct.pack(">H", bank_hi) + struct.pack("<H", 0x8000 + vi * 4) + _VOICE_DESC_TAILS[vi]
                add_chunk(desc_off, desc_bytes)
            skill_voice_codes = list(voice_codes)
        voice_patched = True
        voice_bank_bytes = len(vb_data)

    # 6. Modular 68000 Skill Engine + FX Bank (ONLY compiled when skill_mode is `replace` or `hybrid` with active skills!)
    eng_labels: dict[str, int] | None = None
    eng_bytes = 0
    cmd_bytes = 0
    fx_tiles = 0
    if use_custom_skills:
        for cfl in detect_skill_command_conflicts(skills):
            if cfl.get("severity") == "warning":
                warnings.append(cfl["message"])

        # Synthesize 1:1 glowing phantom clones in volatile RAM directly from the player's own official ROM!
        vbundle = get_vanilla_fighter_bundle(target_slot, str(base_rom_path) if base_rom_path else None)
        fx = build_character_fx_tables_and_bank(
            orig_rom,
            vbundle["clone_pose_frames"],
            skills,
            fx_config=data.get("fx_config"),
            custom_fx_frames=custom_fx_frames,
        )
        add_chunk(arena["fx_meta"], fx["fx_meta"])
        add_chunk(arena["fx_anim"], fx["fx_anim"])
        add_chunk(arena["fx_hbox"], fx["fx_hbox"])
        add_chunk(arena["fx_bank"], fx["fx_bank"][: int(fx["cur_tile"]) * 32])
        fx_tiles = int(fx["cur_tile"])

        merged_anims_for_len = {**orig_anims, **all_anims, **edited_anims}
        anim_frame_counts = {int(k): len(v) for k, v in merged_anims_for_len.items() if isinstance(v, list) and str(k).isdigit()}
        eng_code, eng_labels = assemble_parametric_m68k_engine(
            skills,
            anim_frame_counts=anim_frame_counts,
            char_id=sinfo["char_id"],
            arena=arena,
            voice_codes=skill_voice_codes,
            hybrid_mode=(skill_mode == "hybrid"),
        )
        add_chunk(arena["engine"], eng_code)
        eng_bytes = len(eng_code)

        hybrid_orig = None
        if skill_mode == "hybrid":
            hybrid_orig = {
                "det_addr": sinfo["cmd_det"],
                "det_bytes": bytes.fromhex(sinfo["cmd_det_exp"]),
                "gnd_addr": sinfo["cmd_gnd"],
                "gnd_bytes": bytes.fromhex(sinfo["cmd_gnd_exp"]),
                "air_addr": sinfo["cmd_air"],
                "air_bytes": bytes.fromhex(sinfo["cmd_air_exp"]),
            }

        cmd_code, cmd_labels = assemble_custom_command_engine(
            skills,
            cmd_base=arena["cmd"],
            hybrid_orig=hybrid_orig,
        )
        add_chunk(arena["cmd"], cmd_code)
        cmd_bytes = len(cmd_code)

        add_verified_hook(
            sinfo["cmd_det"],
            sinfo["cmd_det_exp"],
            b"\x4E\xF9" + struct.pack(">I", cmd_labels["mod_cmd_detect"]),
            f"Vanilla Slot {target_slot} Command Detector ({skill_mode}) @ 0x{sinfo['cmd_det']:06X}",
        )
        add_verified_hook(
            sinfo["cmd_gnd"],
            sinfo["cmd_gnd_exp"],
            b"\x4E\xF9" + struct.pack(">I", cmd_labels["mod_cmd_ground"]),
            f"Vanilla Slot {target_slot} Command Ground ({skill_mode}) @ 0x{sinfo['cmd_gnd']:06X}",
        )
        add_verified_hook(
            sinfo["cmd_air"],
            sinfo["cmd_air_exp"],
            b"\x4E\xF9" + struct.pack(">I", cmd_labels["mod_cmd_air"]),
            f"Vanilla Slot {target_slot} Command Air ({skill_mode}) @ 0x{sinfo['cmd_air']:06X}",
        )

    # 6. Native ROM Special Move Overrides (SP cost, Red-HP super threshold, vx/vy, native FX damage)
    #    Shared entries (Genkai/Yusuke/Chu) get isolated per-fighter `$08(a5)` trampolines right after cmd_code!
    from .native_skills import compile_native_move_patches

    tramp_base = arena["cmd"] + ((cmd_bytes + 1) & ~1)
    nm_chunks, nm_tramp_bytes, nm_stats = compile_native_move_patches(
        orig_rom,
        target_slot,
        data.get("native_move_overrides"),
        trampoline_base=tramp_base,
    )
    for addr, payload in nm_chunks:
        add_chunk(addr, payload)
    cmd_bytes += nm_tramp_bytes

    summary = {
        "project_id": mod_id,
        "project_kind": "vanilla_mod",
        "vanilla_slot": target_slot,
        "vanilla_name_zh": sinfo["name_zh"],
        "vanilla_skill_mode": skill_mode,
        "custom_skills_active": len(enabled_skills) if use_custom_skills else 0,
        "native_move_patches": nm_stats,
        "target_slot": target_slot,
        "rom_idx": sinfo["rom_idx"],
        "ram_char_id": sinfo["ram_char_id"],
        "char_id": f"0x{sinfo['char_id']:04X}",
        "mod_idx": mod_idx,
        "unique_frames": 0,
        "total_tiles": 0,
        "max_bank_tiles": MAX_BANK_TILES,
        "bank_kb": 0.0,
        "max_frame_tiles": 0,
        "meta_addr": f"0x{sinfo['orig_meta']:08X}",
        "anim_addr": f"0x{anim_addr_out:08X}",
        "hbox_addr": f"0x{arena['hbox']:08X}" if hbox_bytes else f"0x{sinfo['orig_hbox']:08X}",
        "engine_addr": f"0x{arena['engine']:08X}" if use_custom_skills else "0x00000000",
        "cmd_engine_addr": f"0x{arena['cmd']:08X}" if use_custom_skills else "0x00000000",
        "fx_bank_addr": f"0x{arena['fx_bank']:08X}" if use_custom_skills else "0x00240000",
        "voice_bank_addr": f"0x{arena['voice']:08X}" if voice_patched else "native",
        "voice_codes": [f"0x{vc:02X}" for vc in skill_voice_codes],
        "meta_bytes": 0,
        "anim_bytes": len(anim_bytes),
        "hbox_bytes": len(hbox_bytes),
        "engine_bytes": eng_bytes,
        "cmd_engine_bytes": cmd_bytes,
        "fx_tiles": fx_tiles,
        "voice_patched": voice_patched,
        "voice_bank_bytes": voice_bank_bytes,
        "warnings": warnings,
    }
    return chunks, eng_labels, summary


def _compile_single_mod_into_slot(
    *,
    orig_rom: bytes,
    target_slot: int,
    mod_idx: int,
    mod_id: str,
    data: dict[str, Any],
    frame_loader,
    portrait_arr: np.ndarray | None,
    kanji_arr: np.ndarray | None,
    voices_dir: Path | None,
    prebuilt_voice_bank: bytes | None,
    custom_fx_frames: dict[str, np.ndarray] | None,
    voice_codes: list[int],
    max_rom_limit: int,
    base_rom_path: str | Path | None = None,
) -> tuple[list[tuple[int, bytes]], dict[str, int] | None, dict[str, Any]]:
    """Compile ONE Character Mod into `ROM_FIGHTER_SLOTS[target_slot]` + isolated `get_mod_arena(mod_idx)`.
    Does NOT install the 9 global shared hooks (caller installs them directly for 1 Mod or via shared dispatcher for 2..4 Mods!).
    """
    if data.get("project_kind") == "vanilla_mod":
        return _compile_vanilla_skill_mod_into_slot(
            orig_rom=orig_rom,
            base_rom_path=base_rom_path,
            target_slot=target_slot,
            mod_idx=mod_idx,
            mod_id=mod_id,
            data=data,
            voices_dir=voices_dir,
            prebuilt_voice_bank=prebuilt_voice_bank,
            custom_fx_frames=custom_fx_frames,
            voice_codes=voice_codes,
            max_rom_limit=max_rom_limit,
        )
    if target_slot not in ROM_FIGHTER_SLOTS:
        raise ValueError(f"无效的目标槽位 target_slot={target_slot} (须在 0..10 之间)")
    sinfo = ROM_FIGHTER_SLOTS[target_slot]
    arena = get_mod_arena(mod_idx)
    warnings: list[str] = []
    chunks: list[tuple[int, bytes]] = []

    def add_chunk(addr: int, payload: bytes) -> None:
        assert 0 <= addr and addr + len(payload) <= max_rom_limit, f"Patch chunk OOB: 0x{addr:06X}+{len(payload)} > 0x{max_rom_limit:X}"
        chunks.append((addr, payload))

    def add_verified_hook(addr: int, expected_hex: str, new_bytes: bytes, desc: str) -> None:
        exp = bytes.fromhex(expected_hex)
        act = orig_rom[addr : addr + len(exp)]
        if act != exp:
            raise ValueError(f"官方 ROM 钩子位点校验失败 @ 0x{addr:06X} ({desc}): got {act.hex()}, expected {exp.hex()}")
        assert len(new_bytes) == len(exp)
        add_chunk(addr, new_bytes)

    # 1. 4P CRAM Palettes @ slot's palette table (128 B)
    pals = data.get("palettes", {})
    p1 = snap_palette(pals.get("p1", DEFAULT_P1_PALETTE))
    pal_block = b"".join(encode_cram_palette(snap_palette(pals.get(k, p1))) for k in ("p1", "p2", "p3", "p4"))
    add_chunk(sinfo["pal_addr"], pal_block)

    # 2. 32x32 HUD Portrait (512 B) & 32x16 HUD Kanji Nameplate (256 B via exact 0x0109F6 HUD Name Table!)
    if portrait_arr is not None and portrait_arr.shape == (32, 32):
        add_chunk(sinfo["portrait_addr"], encode_col_major_4bpp(portrait_arr.astype(np.uint8)))
    if kanji_arr is None:
        kanji_arr = render_kanji_nameplate_32x16(data.get("profile", {}).get("kanji", mod_id))
    if kanji_arr.shape == (16, 32):
        kanji_bytes = encode_col_major_4bpp(kanji_arr.astype(np.uint8))
        if target_slot == 3:
            add_chunk(sinfo["kanji_addr"], kanji_bytes)
        else:
            name_ent_off = HUD_NAME_TABLE_ADDR + target_slot * 8
            is_jp_kanji_tbl = (orig_rom[HUD_NAME_TABLE_ADDR : HUD_NAME_TABLE_ADDR + 4] == b"\x01\x5e\x01\x5f")
            if is_jp_kanji_tbl:
                g0, g1, k_addr = _BORROWED_KANJI_SLOTS_JP[mod_idx % len(_BORROWED_KANJI_SLOTS_JP)]
                add_chunk(k_addr, kanji_bytes)
                add_chunk(name_ent_off, struct.pack(">4H", g0, g1, 0x0000, 0xFFFF))
            else:
                # Brazil / Sunset Fighters ROM uses 3-glyph Latin entries; reuse first 2 glyphs of this unused slot!
                g0, g1 = struct.unpack_from(">HH", orig_rom, name_ent_off)
                if g0 > 0 and g1 == g0 + 1:
                    k_addr = HUD_FONT_BASE_ADDR + g0 * 0x80
                    if k_addr + 256 <= len(orig_rom):
                        add_chunk(k_addr, kanji_bytes)
                        add_chunk(name_ent_off, struct.pack(">4H", g0, g1, 0x0000, 0xFFFF))

    # 3. Pack unique frames into slot's 128 KB Fighter Tile Bank
    slot_to_frame: dict[str, str] = data.get("slot_to_frame", {})
    used_names = sorted(set(v for v in slot_to_frame.values() if v))
    if not used_names:
        raise ValueError("至少需要 1 张已映射到槽位的动作帧才能打包角色 Mod！")

    bank_buf = bytearray(MAX_BANK_TILES * 32)
    cur_tile = 0
    frame_descs: dict[str, bytes] = {}
    loaded_frames: dict[str, np.ndarray] = {}
    max_frame_tiles = 0
    over_safe_frames: list[str] = []
    pruned_frames: list[str] = []
    clipped_frames: list[str] = []

    for fname in used_names:
        arr = frame_loader(fname)
        loaded_frames[fname] = arr
        diag = analyze_frame_vdp(arr)
        if diag["over_safe_cap"]:
            over_safe_frames.append(f"{fname}({diag['tiles']}t)")
        if diag["over_hard_cap"]:
            pruned_frames.append(f"{fname}({diag['tiles']}t)")
        if diag["edge_clipped"]:
            clipped_frames.append(fname)

        t_bytes, d_bytes, n_tiles = pack_frame_to_treasure_vdp(
            arr, cur_tile, y_offset_rom=2, max_tiles_per_frame=MAX_TILES_HARD
        )
        if cur_tile + n_tiles > MAX_BANK_TILES:
            raise ValueError(f"128KB 精灵瓦片库溢出！在帧 '{fname}' 处达到 {cur_tile + n_tiles} > {MAX_BANK_TILES} tiles。")
        bank_buf[cur_tile * 32 : (cur_tile + n_tiles) * 32] = t_bytes
        frame_descs[fname] = d_bytes
        max_frame_tiles = max(max_frame_tiles, n_tiles)
        cur_tile += n_tiles

    add_chunk(sinfo["bank_addr"], bytes(bank_buf[: cur_tile * 32]))

    if over_safe_frames:
        warnings.append(f"有 {len(over_safe_frames)} 帧超过 56t 建议上限: {', '.join(over_safe_frames[:5])}")
    if pruned_frames:
        warnings.append(f"有 {len(pruned_frames)} 帧超过 60t 硬上限并已自动裁剪边缘稀疏像素: {', '.join(pruned_frames[:5])}")
    if clipped_frames:
        warnings.append(f"有 {len(clipped_frames)} 帧像素紧贴画布边缘: {', '.join(clipped_frames[:5])}")

    # 4. 156-slot Meta-Sprite Table @ arena['meta'] + verified pointers for this slot
    # CRITICAL MD HARDWARE GUARD: NEVER emit tile_count=0 (0x8000 0x0000)! On real Mega Drive VDP,
    # DMA length 0 wraps to 65,536 words (128KB), wiping the entire 64KB VRAM (HUD, stage & enemy sprites)!
    # Match Treasure's own Slot 7 meta[0] convention: tile_count=1 (32B harmless DMA) + 0 drawn sprite pieces.
    n_slots = 156
    desc_pool = bytearray(b"\x80\x00\x00\x01\x80\x00\x00\x00")
    empty_desc_off = n_slots * 2
    name_to_off: dict[str, int] = {}
    for fname in used_names:
        name_to_off[fname] = n_slots * 2 + len(desc_pool)
        desc_pool.extend(frame_descs[fname])
    table_buf = bytearray(n_slots * 2)
    for slot in range(n_slots):
        fn = slot_to_frame.get(str(slot))
        off = name_to_off[fn] if (fn and fn in name_to_off) else empty_desc_off
        struct.pack_into(">H", table_buf, slot * 2, off)
    full_meta = bytes(table_buf) + bytes(desc_pool)
    assert len(full_meta) <= 0x4000, f"Meta-Sprite table exceeded 16KB: {len(full_meta)}"
    # Verify every single slot's DMA tile_count >= 1 so VDP wraparound VRAM corruption is mathematically impossible!
    for slot in range(n_slots):
        d_off = struct.unpack_from(">H", full_meta, slot * 2)[0]
        dma_tiles = struct.unpack_from(">H", full_meta, d_off + 2)[0]
        assert 1 <= dma_tiles <= MAX_TILES_HARD, f"Unsafe meta-sprite slot {slot}: dma_tiles={dma_tiles}"
    add_chunk(arena["meta"], full_meta)
    orig_meta_hex = struct.pack(">I", sinfo["orig_meta"]).hex()
    for ptr_addr in sinfo["meta_refs"]:
        add_verified_hook(ptr_addr, orig_meta_hex, struct.pack(">I", arena["meta"]), f"Slot {target_slot} Meta ptr @ 0x{ptr_addr:06X}")

    # 5. Relocated Editable Animation Table @ arena['anim'] (with b4 voice remap if using non-Slot-3 voice codes!)
    skills = normalize_skills_commands(data.get("skills", {}))
    edited_anims = dict(data.get("animations", {}))
    proj_startup = skills.get("ground_projectile", {}).get("startup_ticks")
    if proj_startup is not None and "164" in edited_anims and len(edited_anims["164"]) >= 2:
        edited_anims["164"] = [dict(f) for f in edited_anims["164"]]
        edited_anims["164"][1]["dur"] = max(1, min(30, int(proj_startup)))
    bound_aids = {str(int(sk["anim_id"])) for sk in skills.values() if isinstance(sk, dict) and "anim_id" in sk}
    for baid in bound_aids:
        if baid in edited_anims and isinstance(edited_anims[baid], list):
            if any(int(fr.get("dur", 1)) == 255 for fr in edited_anims[baid]):
                edited_anims[baid] = [
                    {**fr, "dur": (6 if int(fr.get("dur", 1)) == 255 else fr["dur"])}
                    for fr in edited_anims[baid]
                ]

    voice_b4_remap: dict[int, int] | None = None
    if list(voice_codes) != list(range(0x06, 0x0E)):
        v2b4 = _build_vcode_to_b4_map(orig_rom)
        voice_b4_remap = {i + 1: v2b4[int(voice_codes[i])] for i in range(8)}

    anim_bytes = build_anim_table_bytes(orig_rom, edited_anims, max_bytes=0x3000, voice_b4_remap=voice_b4_remap)
    add_chunk(arena["anim"], anim_bytes)
    init_addr = sinfo["init_addr"]
    add_verified_hook(
        init_addr + 0x12,
        struct.pack(">I", sinfo["orig_anim"]).hex(),
        struct.pack(">I", arena["anim"]),
        f"Slot {target_slot} Anim ptr @ 0x{init_addr + 0x12:06X}",
    )

    # 6. Relocated Editable Fighter Hitbox Table @ arena['hbox']
    hitboxes = data.get("hitboxes", [])
    hbox_bytes = b""
    if hitboxes:
        hbox_bytes = serialize_fighter_hitbox_table(hitboxes, max_bytes=0x2000)
        add_chunk(arena["hbox"], hbox_bytes)
        add_verified_hook(
            init_addr + 0x1A,
            struct.pack(">I", sinfo["orig_hbox"]).hex(),
            struct.pack(">I", arena["hbox"]),
            f"Slot {target_slot} Hitbox ptr @ 0x{init_addr + 0x1A:06X}",
        )
    elif target_slot != 3:
        # Even if a project omitted custom hitboxes, ensure borrowed slot points to Slot 3's 181-entry hitbox table!
        add_verified_hook(
            init_addr + 0x1A,
            struct.pack(">I", sinfo["orig_hbox"]).hex(),
            struct.pack(">I", ROM_FIGHTER_SLOTS[3]["orig_hbox"]),
            f"Slot {target_slot} Base Hitbox ptr @ 0x{init_addr + 0x1A:06X}",
        )

    # 7. Standardize Physics Table ($90(a5) -> Slot 3), Dizzy Thresholds ($7E/$80), & Weight ($C4)
    if target_slot != 3:
        add_verified_hook(
            init_addr + 0x22,
            struct.pack(">I", sinfo["orig_tbl90"]).hex(),
            struct.pack(">I", SLOT3_TBL90_ADDR),
            f"Slot {target_slot} Physics tbl90 @ 0x{init_addr + 0x22:06X}",
        )
    dizzy = max(16, min(120, int(data.get("profile", {}).get("dizzy_threshold", 48))))
    if struct.unpack_from(">H", orig_rom, init_addr + 0x36)[0] == 0x3B7C:
        add_chunk(init_addr + 0x38, struct.pack(">H", dizzy))
    if struct.unpack_from(">H", orig_rom, init_addr + 0x3C)[0] == 0x3B7C:
        add_chunk(init_addr + 0x3E, struct.pack(">H", dizzy))
    if target_slot != 3 and struct.unpack_from(">H", orig_rom, init_addr + 0x42)[0] == 0x3B7C:
        add_chunk(init_addr + 0x44, struct.pack(">H", 0x0006))

    # 8. Standalone 64KB FX + 1:1 Character-Own Clone Bank & Modular 68000 Engine
    for cfl in detect_skill_command_conflicts(skills):
        if cfl.get("severity") == "warning":
            warnings.append(cfl["message"])

    from .fx_builder import BODY_BOMB_ORBIT_VRAM
    from .skill_forge import uses_bomb_orbits
    if uses_bomb_orbits(normalize_skills_commands(data.get("skills"))) and max_frame_tiles > BODY_BOMB_ORBIT_VRAM:
        raise ValueError(f"绕身暗弹预留了 10 个瓦片，角色单帧上限为 {BODY_BOMB_ORBIT_VRAM}")
    fx = build_character_fx_tables_and_bank(
        orig_rom,
        loaded_frames,
        skills,
        fx_config=data.get("fx_config"),
        custom_fx_frames=custom_fx_frames,
    )
    add_chunk(arena["fx_meta"], fx["fx_meta"])
    add_chunk(arena["fx_anim"], fx["fx_anim"])
    add_chunk(arena["fx_hbox"], fx["fx_hbox"])
    add_chunk(arena["fx_bank"], fx["fx_bank"][: int(fx["cur_tile"]) * 32])
    fx_tiles = int(fx["cur_tile"])

    anim_frame_counts = {int(k): len(v) for k, v in edited_anims.items() if isinstance(v, list) and k.isdigit()}
    eng_code, eng_labels = assemble_parametric_m68k_engine(
        skills,
        anim_frame_counts=anim_frame_counts,
        char_id=sinfo["char_id"],
        arena=arena,
        voice_codes=voice_codes,
    )
    add_chunk(arena["engine"], eng_code)

    cmd_code, cmd_labels = assemble_custom_command_engine(skills, cmd_base=arena["cmd"])
    add_chunk(arena["cmd"], cmd_code)

    # Per-slot Custom Command Parser Hooks (strictly this slot's entry via 0x015C20/0x015F0E/0x015F34)
    add_verified_hook(
        sinfo["cmd_det"],
        sinfo["cmd_det_exp"],
        b"\x4E\xF9" + struct.pack(">I", cmd_labels["mod_cmd_detect"]),
        f"Slot {target_slot} Custom Command Detector @ 0x{sinfo['cmd_det']:06X}",
    )
    add_verified_hook(
        sinfo["cmd_gnd"],
        sinfo["cmd_gnd_exp"],
        b"\x4E\xF9" + struct.pack(">I", cmd_labels["mod_cmd_ground"]),
        f"Slot {target_slot} Custom Command Ground @ 0x{sinfo['cmd_gnd']:06X}",
    )
    add_verified_hook(
        sinfo["cmd_air"],
        sinfo["cmd_air_exp"],
        b"\x4E\xF9" + struct.pack(">I", cmd_labels["mod_cmd_air"]),
        f"Slot {target_slot} Custom Command Air @ 0x{sinfo['cmd_air']:06X}",
    )

    # 9. Optional 32 KB Z80 4-bit DPCM Voice Bank @ arena['voice'] (always inside 0x2E0000..0x2FFFFF!)
    vb_data: bytes | None = None
    if voices_dir is not None and voices_dir.exists() and any(voices_dir.glob("*.wav")):
        with tempfile.TemporaryDirectory() as vtd:
            tmp_vb = Path(vtd) / "voice_bank.bin"
            vrep = compile_project_voice_bank(voices_dir, data.get("voices", default_voices_config()), tmp_vb)
            if vrep.get("trimmed_scale", 1.0) < 1.0:
                warnings.append(f"Z80 语音库总时长略超 32KB 上限，已按 {vrep['trimmed_scale']:.2f}x 比例自动淡出裁切")
            if tmp_vb.exists():
                vb_data = tmp_vb.read_bytes()
    elif prebuilt_voice_bank:
        vb_data = prebuilt_voice_bank

    voice_patched = False
    voice_bank_bytes = 0
    if vb_data and len(vb_data) <= 0x8000:
        add_chunk(arena["voice"], vb_data)
        bank_hi = (arena["voice"] >> 8) & 0xFFFF
        for vi in range(8):
            vc = int(voice_codes[vi])
            desc_off = 0x0380A8 + (vc - 6) * 8
            desc_bytes = struct.pack(">H", bank_hi) + struct.pack("<H", 0x8000 + vi * 4) + _VOICE_DESC_TAILS[vi]
            add_chunk(desc_off, desc_bytes)
        voice_patched = True
        voice_bank_bytes = len(vb_data)

    summary = {
        "project_id": mod_id,
        "target_slot": target_slot,
        "rom_idx": sinfo["rom_idx"],
        "ram_char_id": sinfo["ram_char_id"],
        "char_id": f"0x{sinfo['char_id']:04X}",
        "mod_idx": mod_idx,
        "unique_frames": len(used_names),
        "total_tiles": cur_tile,
        "max_bank_tiles": MAX_BANK_TILES,
        "bank_kb": round(cur_tile * 32 / 1024.0, 1),
        "max_frame_tiles": max_frame_tiles,
        "meta_addr": f"0x{arena['meta']:08X}",
        "anim_addr": f"0x{arena['anim']:08X}",
        "hbox_addr": f"0x{arena['hbox']:08X}",
        "engine_addr": f"0x{arena['engine']:08X}",
        "cmd_engine_addr": f"0x{arena['cmd']:08X}",
        "fx_bank_addr": f"0x{arena['fx_bank']:08X}",
        "voice_bank_addr": f"0x{arena['voice']:08X}",
        "voice_codes": [f"0x{vc:02X}" for vc in voice_codes],
        "meta_bytes": len(full_meta),
        "anim_bytes": len(anim_bytes),
        "hbox_bytes": len(hbox_bytes),
        "engine_bytes": len(eng_code),
        "cmd_engine_bytes": len(cmd_code),
        "fx_tiles": fx_tiles,
        "voice_patched": voice_patched,
        "voice_bank_bytes": voice_bank_bytes,
        "warnings": warnings,
    }
    return chunks, eng_labels, summary


def _append_global_engine_hooks(
    orig_rom: bytes,
    chunks: list[tuple[int, bytes]],
    labels: dict[str, int],
    *,
    patch_line2_cram: bool = False,
    patch_line3_cram: bool = True,
) -> None:
    """Install the 9 verified global state-machine & FX-bank hooks pointing to `labels`."""
    def add_verified_hook(addr: int, expected_hex: str, new_bytes: bytes, desc: str) -> None:
        exp = bytes.fromhex(expected_hex)
        act = orig_rom[addr : addr + len(exp)]
        if act != exp:
            raise ValueError(f"官方 ROM 全局钩子位点校验失败 @ 0x{addr:06X} ({desc}): got {act.hex()}, expected {exp.hex()}")
        assert len(new_bytes) == len(exp)
        chunks.append((addr, new_bytes))

    jsr_fx = b"\x4E\xB9" + struct.pack(">I", labels["hook_fx_bank"]) + b"\x4E\x71"
    add_verified_hook(0x013170, "2B 7C 00 24 00 00 00 20", jsr_fx, "FX Bank Hook: Rei-Gun")
    add_verified_hook(0x012CCE, "2B 7C 00 24 00 00 00 20", jsr_fx, "FX Bank Hook: Shotgun")
    add_verified_hook(0x0134FC, "2B 7C 00 24 00 00 00 20", jsr_fx, "FX Bank Hook: Flash")

    add_verified_hook(0x01A2F2, "2B 6D 00 9C 00 44", b"\x4E\xF9" + struct.pack(">I", labels["mod_st15"]), "State 0x15")
    add_verified_hook(0x01A430, "0C 2D 00 01 00 60", b"\x4E\xF9" + struct.pack(">I", labels["mod_st17"]), "State 0x17")
    add_verified_hook(0x01AFC8, "0C 2D 00 01 00 60", b"\x4E\xF9" + struct.pack(">I", labels["mod_st22"]), "State 0x22")
    add_verified_hook(
        0x018F00,
        "1B 7C 00 A6 00 5F 1B 7C 00 21 00 5D",
        b"\x4E\xF9" + struct.pack(">I", labels["mod_enter_st21"]) + b"\x4E\x71\x4E\x71\x4E\x71",
        "Entry 0x018F00",
    )
    add_verified_hook(0x01AEFA, "0C 2D 00 01 00 60", b"\x4E\xF9" + struct.pack(">I", labels["mod_st21"]), "State 0x21")
    add_verified_hook(0x01B146, "0C 2D 00 01 00 60", b"\x4E\xF9" + struct.pack(">I", labels["mod_st23"]), "State 0x23")
    if "body_bombs_hit" in labels:
        damage_hook = b"\x4E\xB9" + struct.pack(">I", labels["body_bombs_hit"]) + b"\x4E\x71"
        add_verified_hook(0x01F424, "91 6C 00 78 10 2B 00 66", damage_hook, "Clean melee damage")
        reset_hook = b"\x4E\xB9" + struct.pack(">I", labels["body_bombs_round_reset"])
        add_verified_hook(0x012708, "3B 7C 00 DF 00 78", reset_hook, "Round initial HP and equipped bombs")
    if "body_bombs_draw" in labels:
        render_hook = b"\x4E\xB9" + struct.pack(">I", labels["body_bombs_draw"])
        add_verified_hook(0x015B78,"4E B9 00 01 EB 40",render_hook,"Body bomb overlay")
    if "body_bombs_launch" in labels:
        launch_hook = b"\x4E\xB9" + struct.pack(">I", labels["body_bombs_launch"]) + b"\x4E\x71"
        add_verified_hook(0x01F50A, "D4 FC 00 10 B4 F8 A0 08", launch_hook, "Body bomb knockback")

    # Standardize CRAM Line 3 (2P) indices 3,4,5 to RED/ORANGE/GOLD (matching Line 1 / 1P) so 2P/4P Mods & FX
    # render in authentic colors while keeping Line 0 (stage) & Line 2 (classic cyan SP bar in 1v1) untouched!
    # In 2..4 simultaneous multi-Mod matches (4P), also standardize Line 2 (3P) for full 4-seat color fidelity.
    if patch_line2_cram and orig_rom[MASTER_CRAM_LINE2_IDX3 : MASTER_CRAM_LINE2_IDX3 + 6] == bytes.fromhex("0C200E800EE4"):
        chunks.append((MASTER_CRAM_LINE2_IDX3, STD_FIRE_CRAM_345))
    if patch_line3_cram and orig_rom[MASTER_CRAM_LINE3_IDX3 : MASTER_CRAM_LINE3_IDX3 + 6] == bytes.fromhex("008002C00AE6"):
        chunks.append((MASTER_CRAM_LINE3_IDX3, STD_FIRE_CRAM_345))


def _finalize_checksum_and_serialize(
    orig_rom: bytes,
    rom_crc32: str,
    chunks: list[tuple[int, bytes]],
    *,
    expand_to_4mb: bool = False,
) -> tuple[bytes, int, int]:
    """Compute MD header checksum in volatile RAM (optionally expanding to 4MB) and serialize `.yyhpatch`."""
    target_sz = MAX_EXPANDED_ROM_SIZE if expand_to_4mb else len(orig_rom)
    sim = bytearray(orig_rom)
    if target_sz > len(sim):
        sim.extend(b"\xFF" * (target_sz - len(sim)))
        # Update SEGA MD header ROM end address @ 0x01A4 from 0x002FFFFF -> 0x003FFFFF
        chunks.append((0x01A4, struct.pack(">I", target_sz - 1)))
    for off, pl in chunks:
        assert 0 <= off and off + len(pl) <= target_sz, f"Final chunk OOB: 0x{off:06X}+{len(pl)} > 0x{target_sz:X}"
        sim[off : off + len(pl)] = pl
    csum = 0
    for pos in range(0x200, len(sim), 2):
        csum = (csum + ((sim[pos] << 8) | sim[pos + 1])) & 0xFFFF
    chunks.append((0x018E, struct.pack(">H", csum)))
    return _serialize_yyhpatch(rom_crc32, chunks), csum, target_sz


def _compute_mod_chunks_and_report(
    *,
    mod_id: str,
    data: dict[str, Any],
    frame_loader,
    portrait_arr: np.ndarray | None,
    kanji_arr: np.ndarray | None,
    voices_dir: Path | None,
    prebuilt_voice_bank: bytes | None,
    custom_fx_frames: dict[str, np.ndarray] | None = None,
    base_rom_path: str | Path | None = None,
    target_slot: int = 3,
    used_vanilla_slots: set[int] | None = None,
) -> tuple[bytes, dict[str, Any]]:
    """Core pure-in-memory single-Mod delta generator (3MB compatible). NEVER writes any `.md` ROM file to disk!"""
    t0 = time.perf_counter()
    rom_info = verify_official_rom(base_rom_path)
    orig_rom: bytes = rom_info["bytes"]
    rom_crc32: str = rom_info["crc32"]

    if data.get("project_kind") == "vanilla_mod" and data.get("vanilla_slot") is not None:
        target_slot = int(data["vanilla_slot"])

    voice_codes = allocate_free_voice_codes([target_slot], used_vanilla_slots=used_vanilla_slots)[0]
    chunks, eng_labels, summary = _compile_single_mod_into_slot(
        orig_rom=orig_rom,
        target_slot=target_slot,
        mod_idx=0,
        mod_id=mod_id,
        data=data,
        frame_loader=frame_loader,
        portrait_arr=portrait_arr,
        kanji_arr=kanji_arr,
        voices_dir=voices_dir,
        prebuilt_voice_bank=prebuilt_voice_bank,
        custom_fx_frames=custom_fx_frames,
        voice_codes=voice_codes,
        max_rom_limit=len(orig_rom),
        base_rom_path=rom_info["path"],
    )
    if eng_labels is not None:
        is_orig = data.get("project_kind") != "vanilla_mod"
        _append_global_engine_hooks(orig_rom, chunks, eng_labels, patch_line3_cram=is_orig)
    patch_bytes, csum, target_sz = _finalize_checksum_and_serialize(orig_rom, rom_crc32, chunks, expand_to_4mb=False)

    report = {
        "ok": True,
        "mode": "runtime_ram_mod_patch",
        "zero_rom_modified_on_disk": True,
        "base_rom": rom_info["path"],
        "base_rom_crc32": rom_crc32,
        "base_rom_label": rom_info["label"],
        "target_rom_size": target_sz,
        "patch_bytes": len(patch_bytes),
        "patch_chunks": len(chunks),
        "checksum": f"0x{csum:04X}",
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
        "verified_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        **summary,
    }
    return patch_bytes, report


def build_runtime_mod_patch_from_project(
    pid: str,
    *,
    out_patch_path: Path | None = None,
    base_rom_path: str | Path | None = None,
    target_slot: int | None = None,
    used_vanilla_slots: set[int] | None = None,
) -> tuple[bytes, dict[str, Any]]:
    """Verify & generate an in-memory runtime `.yyhpatch` delta for Studio project `pid` (ZERO `.md` ROM written!)."""
    pdir = project_dir(pid)
    data = load_project_json(pid)
    if target_slot is None:
        target_slot = int(data["vanilla_slot"]) if (data.get("project_kind") == "vanilla_mod" and data.get("vanilla_slot") is not None) else 3
    port_arr = np.load(pdir / "portrait.npy").astype(np.uint8) if (pdir / "portrait.npy").exists() else None
    kanji_arr = np.load(pdir / "kanji.npy").astype(np.uint8) if (pdir / "kanji.npy").exists() else None
    vdir = pdir / "voices"
    vb_raw = (pdir / "voice_bank.bin").read_bytes() if (pdir / "voice_bank.bin").exists() else None

    patch_bytes, report = _compute_mod_chunks_and_report(
        mod_id=pid,
        data=data,
        frame_loader=lambda fn: load_frame_npy(pid, fn),
        portrait_arr=port_arr,
        kanji_arr=kanji_arr,
        voices_dir=vdir if vdir.exists() else None,
        prebuilt_voice_bank=vb_raw,
        custom_fx_frames=load_all_custom_fx_frames(pid),
        base_rom_path=base_rom_path,
        target_slot=target_slot,
        used_vanilla_slots=used_vanilla_slots,
    )

    # Clean up any legacy modified `.md` file from pre-compliance versions!
    build_dir = pdir / "build"
    build_dir.mkdir(parents=True, exist_ok=True)
    for stale_md in build_dir.glob("*.md"):
        try:
            stale_md.unlink()
        except OSError:
            pass
    (build_dir / "mod_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    if out_patch_path is not None:
        out_patch_path.parent.mkdir(parents=True, exist_ok=True)
        out_patch_path.write_bytes(patch_bytes)
    return patch_bytes, report


def _compile_yyhchar_zip_into_slot(
    *,
    orig_rom: bytes,
    target_slot: int,
    mod_idx: int,
    yyhchar_path: str | Path,
    voice_codes: list[int],
    max_rom_limit: int,
    base_rom_path: str | Path | None = None,
) -> tuple[list[tuple[int, bytes]], dict[str, int] | None, dict[str, Any]]:
    """Read one `.yyhchar` ZIP purely in memory and compile its chunks into `target_slot` + `mod_idx`."""
    from PIL import Image

    zp = Path(yyhchar_path)
    if not zp.is_file():
        raise FileNotFoundError(f"角色 Mod 文件不存在: {zp}")

    with zipfile.ZipFile(zp, "r") as zf:
        if "character.json" not in zf.namelist():
            raise ValueError(f"无效的 .yyhchar Mod 包（缺少 character.json）: {zp.name}")
        data = json.loads(zf.read("character.json").decode("utf-8"))
        mod_id = sanitize_project_id(data.get("id") or zp.stem)
        pal = snap_palette(data.get("palettes", {}).get("p1", DEFAULT_P1_PALETTE))

        frame_cache: dict[str, np.ndarray] = {}

        def _load_zip_frame(fname: str) -> np.ndarray:
            if fname in frame_cache:
                return frame_cache[fname]
            member = f"frames/{fname}.png"
            if member not in zf.namelist():
                arr = np.zeros((CANVAS_H, CANVAS_W), dtype=np.uint8)
            else:
                im = Image.open(io.BytesIO(zf.read(member))).convert("RGBA")
                arr = rgba_to_indexed_exact_or_nearest(im, pal)
                if arr.shape != (CANVAS_H, CANVAS_W):
                    c = np.zeros((CANVAS_H, CANVAS_W), dtype=np.uint8)
                    h, w = min(CANVAS_H, arr.shape[0]), min(CANVAS_W, arr.shape[1])
                    c[:h, :w] = arr[:h, :w]
                    arr = c
            frame_cache[fname] = arr
            return arr

        port_arr = None
        if "portrait.png" in zf.namelist():
            im = Image.open(io.BytesIO(zf.read("portrait.png"))).convert("RGBA").resize((32, 32), Image.NEAREST)
            port_arr = rgba_to_indexed_exact_or_nearest(im, pal)

        kanji_arr = None
        if "kanji.png" in zf.namelist():
            im = Image.open(io.BytesIO(zf.read("kanji.png"))).convert("RGBA").resize((32, 16), Image.NEAREST)
            kanji_arr = rgba_to_indexed_exact_or_nearest(im, pal)

        custom_fx_zip: dict[str, np.ndarray] = {}
        for m in zf.namelist():
            if m.startswith("fx_frames/") and m.endswith(".png"):
                fkey = Path(m).stem
                if fkey in FX_SPEC_BY_KEY:
                    spec = FX_SPEC_BY_KEY[fkey]
                    im = Image.open(io.BytesIO(zf.read(m))).convert("RGBA").resize((spec["w"], spec["h"]), Image.NEAREST)
                    custom_fx_zip[fkey] = rgba_to_indexed_exact_or_nearest(im, pal)

        with tempfile.TemporaryDirectory() as vtd:
            vdir = Path(vtd) / "voices"
            has_wavs = False
            for m in zf.namelist():
                if m.startswith("voices/") and m.endswith(".wav"):
                    vdir.mkdir(parents=True, exist_ok=True)
                    (vdir / Path(m).name).write_bytes(zf.read(m))
                    has_wavs = True
            vb_raw = zf.read("voice_bank.bin") if "voice_bank.bin" in zf.namelist() else None
            return _compile_single_mod_into_slot(
                orig_rom=orig_rom,
                target_slot=target_slot,
                mod_idx=mod_idx,
                mod_id=mod_id,
                data=data,
                frame_loader=_load_zip_frame,
                portrait_arr=port_arr,
                kanji_arr=kanji_arr,
                voices_dir=vdir if has_wavs else None,
                prebuilt_voice_bank=vb_raw,
                custom_fx_frames=custom_fx_zip,
                voice_codes=voice_codes,
                max_rom_limit=max_rom_limit,
                base_rom_path=base_rom_path,
            )


def build_runtime_mod_patch_from_yyhchar(
    yyhchar_path: str | Path,
    *,
    out_patch_path: Path | None = None,
    base_rom_path: str | Path | None = None,
    target_slot: int = 3,
    used_vanilla_slots: set[int] | None = None,
) -> tuple[bytes, dict[str, Any]]:
    """Load a copyright-free `.yyhchar` community Mod ZIP and generate an ephemeral `.yyhpatch` runtime delta in memory."""
    return build_multi_mod_runtime_patch(
        [(target_slot, yyhchar_path)],
        used_vanilla_slots=used_vanilla_slots,
        out_patch_path=out_patch_path,
        base_rom_path=base_rom_path,
    )


def build_multi_mod_runtime_patch(
    mod_assignments: list[tuple[int, str | Path]],
    *,
    used_vanilla_slots: set[int] | None = None,
    out_patch_path: Path | None = None,
    base_rom_path: str | Path | None = None,
) -> tuple[bytes, dict[str, Any]]:
    """Compile 1..4 simultaneous `.yyhchar` Character Mods onto disjoint borrowed slots in ONE unified `.yyhpatch`.

    - 1 Mod: stays strictly inside the original 3 MB ROM address space (`<= 0x2FFFFF`, 100% BizHawk & HD-2D compatible!).
    - 2..4 Mods: dynamically expands the volatile in-RAM ROM buffer to 4 MB (`0x400000`) with isolated 256 KB arenas
      (`0x300000..0x3BFFFF`), shared dispatcher @ `0x002D8000`, and 4 native 32 KB Z80 voice banks inside `0x2E0000..0x2FFFFF`!
    - ZERO modified `.md` ROMs are ever written to disk.
    """
    if not mod_assignments:
        raise ValueError("build_multi_mod_runtime_patch 至少需要 1 个 (target_slot, yyhchar_path) 挂载项")
    if len(mod_assignments) > 4:
        raise ValueError(f"单场最多同时挂载 4 个角色 Mod（收到 {len(mod_assignments)} 个）")

    slots_list = [int(sl) for sl, _ in mod_assignments]
    if len(set(slots_list)) != len(slots_list):
        raise ValueError(f"目标槽位冲突（存在重复槽位）: {slots_list}")
    used_van = set(used_vanilla_slots or set())
    overlap_van = used_van & set(slots_list)
    if overlap_van:
        raise ValueError(f"挂载槽位与当前对局原版出战角色冲突: {sorted(overlap_van)}")

    t0 = time.perf_counter()
    rom_info = verify_official_rom(base_rom_path)
    orig_rom: bytes = rom_info["bytes"]
    rom_crc32: str = rom_info["crc32"]

    expand_to_4mb = len(mod_assignments) >= 2
    max_rom_limit = MAX_EXPANDED_ROM_SIZE if expand_to_4mb else len(orig_rom)
    all_voice_codes = allocate_free_voice_codes(slots_list, used_vanilla_slots=used_van)

    all_chunks: list[tuple[int, bytes]] = []
    dispatch_entries: list[dict[str, Any]] = []
    mod_summaries: list[dict[str, Any]] = []
    all_warnings: list[str] = []

    for mod_idx, (target_slot, mod_path) in enumerate(mod_assignments):
        chunks_i, eng_labels_i, sum_i = _compile_yyhchar_zip_into_slot(
            orig_rom=orig_rom,
            target_slot=int(target_slot),
            mod_idx=mod_idx,
            yyhchar_path=mod_path,
            voice_codes=all_voice_codes[mod_idx],
            max_rom_limit=max_rom_limit,
            base_rom_path=rom_info["path"],
        )
        all_chunks.extend(chunks_i)
        eff_slot = int(sum_i["target_slot"])
        if eng_labels_i is not None:
            dispatch_entries.append({
                "slot": eff_slot,
                "char_id": ROM_FIGHTER_SLOTS[eff_slot]["char_id"],
                "labels": eng_labels_i,
            })
        mod_summaries.append(sum_i)
        all_warnings.extend(sum_i.get("warnings", []))

    has_original_mod = any(m.get("project_kind") != "vanilla_mod" for m in mod_summaries)
    if len(dispatch_entries) == 0:
        dispatcher_bytes = 0
    elif len(dispatch_entries) == 1:
        _append_global_engine_hooks(
            orig_rom,
            all_chunks,
            dispatch_entries[0]["labels"],
            patch_line2_cram=(len(mod_assignments) > 1 and has_original_mod),
            patch_line3_cram=has_original_mod,
        )
        dispatcher_bytes = 0
    else:
        disp_code, disp_labels = assemble_multi_mod_dispatcher(dispatch_entries, base=DISPATCH_BASE)
        all_chunks.append((DISPATCH_BASE, disp_code))
        _append_global_engine_hooks(
            orig_rom,
            all_chunks,
            disp_labels,
            patch_line2_cram=has_original_mod,
            patch_line3_cram=has_original_mod,
        )
        dispatcher_bytes = len(disp_code)

    expand_to_4mb = any(off + len(pl) > len(orig_rom) for off, pl in all_chunks)
    patch_bytes, csum, target_sz = _finalize_checksum_and_serialize(
        orig_rom, rom_crc32, all_chunks, expand_to_4mb=expand_to_4mb
    )

    if out_patch_path is not None:
        out_patch_path.parent.mkdir(parents=True, exist_ok=True)
        out_patch_path.write_bytes(patch_bytes)

    first_sum = mod_summaries[0]
    report = {
        "ok": True,
        "mode": "runtime_ram_multi_mod_patch" if len(mod_summaries) > 1 else "runtime_ram_mod_patch",
        "zero_rom_modified_on_disk": True,
        "base_rom": rom_info["path"],
        "base_rom_crc32": rom_crc32,
        "base_rom_label": rom_info["label"],
        "target_rom_size": target_sz,
        "expanded_4mb": expand_to_4mb,
        "mod_count": len(mod_summaries),
        "mods": mod_summaries,
        "dispatcher_bytes": dispatcher_bytes,
        "patch_bytes": len(patch_bytes),
        "patch_chunks": len(all_chunks),
        "checksum": f"0x{csum:04X}",
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
        "verified_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        # Preserve top-level single-mod report fields for full backwards compatibility
        **first_sum,
        "warnings": all_warnings,
    }
    return patch_bytes, report


# =============================================================================
# Launcher Character Mod Registry (`char_mods/*.yyhchar`) — Zero ROM Bytes!
# =============================================================================
def scan_char_mods(mods_root: Path | None = None) -> list[dict[str, Any]]:
    """Scan all installed `.yyhchar` community character mods under `char_mods/`."""
    base = mods_root if mods_root is not None else get_char_mods_dir()
    if not base.exists():
        return []
    out: list[dict[str, Any]] = []
    for zp in sorted(base.glob("*.yyhchar")):
        if not zp.is_file():
            continue
        try:
            with zipfile.ZipFile(zp, "r") as zf:
                if "character.json" not in zf.namelist():
                    continue
                d = json.loads(zf.read("character.json").decode("utf-8"))
                prof = d.get("profile", {})
                names = zf.namelist()
                n_frames = sum(1 for n in names if n.startswith("frames/") and n.endswith(".png"))
                n_voices = sum(1 for n in names if n.startswith("voices/") and n.endswith(".wav"))
                out.append({
                    "id": zp.stem,
                    "path": str(zp.resolve()),
                    "filename": zp.name,
                    "size_kb": round(zp.stat().st_size / 1024.0, 1),
                    "name": prof.get("name", zp.stem),
                    "kanji": prof.get("kanji", ""),
                    "title": prof.get("title", ""),
                    "author": prof.get("author", "Community"),
                    "version": prof.get("version", "1.0"),
                    "project_kind": d.get("project_kind", "original"),
                    "vanilla_slot": d.get("vanilla_slot"),
                    "vanilla_skill_mode": d.get("vanilla_skill_mode"),
                    "n_frames": n_frames,
                    "n_voices": n_voices,
                })
        except Exception:
            continue
    return out


def install_yyhchar_bytes_to_launcher(
    zip_bytes: bytes,
    override_id: str | None = None,
    mods_root: Path | None = None,
) -> dict[str, Any]:
    """Validate (rejects any copyrighted ROM files inside!), atomically write, and SHA-256 readback-verify a `.yyhchar` Mod."""
    import hashlib
    from .storage_core import atomic_write_bytes

    base = mods_root if mods_root is not None else get_char_mods_dir()
    base.mkdir(parents=True, exist_ok=True)
    expected_sha256 = hashlib.sha256(zip_bytes).hexdigest()
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        names = zf.namelist()
        if "character.json" not in names:
            raise ValueError("无效的 .yyhchar 角色 Mod：缺少 character.json")
        for info in zf.infolist():
            low = info.filename.lower()
            if low.endswith((".gen", ".smd", ".rom")) or (low.endswith(".md") and Path(low).name != "readme.md"):
                raise ValueError(f"合规拦截：Mod 包中严禁包含 ROM 镜像文件 ({info.filename})！")
        d = json.loads(zf.read("character.json").decode("utf-8"))
        mod_id = sanitize_project_id(override_id or d.get("id") or d.get("profile", {}).get("name", "char_mod"))
        dst = base / f"{mod_id}.yyhchar"
        atomic_write_bytes(dst, zip_bytes)
        actual_sha256 = hashlib.sha256(dst.read_bytes()).hexdigest()
        if actual_sha256 != expected_sha256:
            raise IOError(f"安装后文件校验失败: expected={expected_sha256[:12]} actual={actual_sha256[:12]}")
        prof = d.get("profile", {})
        return {
            "ok": True,
            "installed": True,
            "activated": False,
            "status": "installed",
            "id": mod_id,
            "path": str(dst.resolve()),
            "name": prof.get("name", mod_id),
            "size_kb": round(len(zip_bytes) / 1024.0, 1),
            "sha256": actual_sha256,
            "verified_readback": True,
        }


def install_project_as_char_mod(
    pid: str,
    activate_in_launcher: bool = True,
    *,
    prebuilt_bytes: bytes | None = None,
    revision: str | None = None,
    mods_root: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, Any]:
    """Install a single immutable `.yyhchar` candidate into `char_mods/`, with atomic settings activation & failure isolation."""
    from .project_io import get_project_revision, update_project_review_state

    eff_rev = revision
    if eff_rev is None:
        try:
            eff_rev = get_project_revision(pid)["revision"]
        except Exception:
            eff_rev = None
    zbytes = prebuilt_bytes if prebuilt_bytes is not None else export_yyhchar_bytes(pid)
    res = install_yyhchar_bytes_to_launcher(zbytes, override_id=pid, mods_root=mods_root)
    res["revision"] = eff_rev

    if activate_in_launcher:
        us = settings_path if settings_path is not None else get_user_settings_path()
        try:
            cfg: dict[str, Any] = {}
            if us.exists():
                raw_txt = us.read_text(encoding="utf-8")
                parsed = json.loads(raw_txt)
                if not isinstance(parsed, dict):
                    raise ValueError("user_settings.json 根节点不是 JSON 对象，拒绝覆盖")
                cfg = parsed
            cfg["active_char_mod"] = res["id"]
            # Also ensure it is not in disabled_char_mods
            if isinstance(cfg.get("disabled_char_mods"), list):
                cfg["disabled_char_mods"] = [x for x in cfg["disabled_char_mods"] if x != res["id"]]
            _write_user_settings_atomic(us, cfg)
            res["activated"] = True
            res["status"] = "installed_and_activated"
        except Exception as exc:
            res["ok"] = False
            res["installed"] = True
            res["activated"] = False
            res["status"] = "copied_not_activated"
            res["error"] = f"已复制到 char_mods/，但写入启动器设置激活失败: {exc}"
            res["activation_error"] = str(exc)
    else:
        res["activated"] = False
        res["status"] = "installed_only"

    try:
        update_project_review_state(
            pid,
            {
                "delivery": {
                    "installed": True,
                    "activated": bool(res.get("activated")),
                    "sha256": res.get("sha256"),
                    "installed_path": res.get("path"),
                    "installed_revision": eff_rev,
                    "verified_readback": bool(res.get("verified_readback")),
                }
            },
        )
    except Exception:
        pass
    return res


def remove_char_mod(mod_id: str, mods_root: Path | None = None, *, permanent: bool = False) -> Path | bool:
    """Remove a Character Mod from active `char_mods/`.
    By default (`permanent=False`), NEVER destroys the user's `.yyhchar` file — safely moves it into
    `char_mods/archived/<mod_id>.yyhchar` so it can always be re-imported later!
    """
    base = mods_root if mods_root is not None else get_char_mods_dir()
    clean_id = sanitize_project_id(mod_id)
    p = base / f"{clean_id}.yyhchar"
    if not p.exists():
        return False
    if permanent:
        p.unlink()
        return True
    arch_dir = base / "archived"
    arch_dir.mkdir(parents=True, exist_ok=True)
    dst = arch_dir / p.name
    if dst.exists():
        dst.unlink()
    p.replace(dst)
    return dst
