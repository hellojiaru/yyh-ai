# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Zero-Asset, In-Memory Official ROM Fighter Decoder for YYH Character Studio (v1.6).

Compliance Architecture:
  - Reads ONLY from the player's own CRC32-verified Official Mega Drive ROM in volatile RAM.
  - NEVER writes any decoded vanilla sprite PNG/NPY, portrait, kanji, or audio to disk!
  - Decodes Treasure's exact 1994 formats for all 11 official fighters (`slot` 0..10):
      * Multi-DMA (1..4 chunks) + piece-level H/V-flip Meta-Sprites onto 112x112 canvas
      * 4P 9-bit CRAM palettes (`pal_addr`, 128 B)
      * 32x32 HUD portrait (`portrait_addr`, 512 B) & 32x16 HUD kanji nameplate
      * 192-entry Animation Script Table & 141..191-entry Hitbox Table
      * Combat physics table (`tbl90`, 30 B: walk speed, jump velocity, gravity, air speed, dash)
      * Native dizzy threshold & weight (`init_addr + 0x38 / +0x44`)
"""
from __future__ import annotations

import struct
from typing import Any

import numpy as np

from .md_vdp import (
    CANVAS_CENTER_X,
    CANVAS_H,
    CANVAS_W,
    analyze_frame_vdp,
    decode_col_major_4bpp,
    decode_cram_palette,
    snap_palette,
)
from .mod_patcher import (
    HUD_FONT_BASE_ADDR,
    HUD_NAME_TABLE_ADDR,
    ROM_FIGHTER_SLOTS,
    verify_official_rom,
)
from .treasure_tables import (
    ANIM_META_BY_ID,
    parse_animation_table,
    parse_fighter_hitbox_table,
)
from .voice_bank import compute_waveform_peaks, decode_dpcm_4bit

# Virtual frame name convention for zero-disk-storage vanilla ROM frames
VANILLA_FRAME_PREFIX = "rom_slot_"

# Curated native move summaries (100% verified against cmd_det 0x01E8D0/0x01E972 & State Jump Table 0x015A68)
VANILLA_NATIVE_MOVES: dict[int, list[dict[str, str]]] = {
    0: [
        {"name": "灵丸 (8级蓄力)", "input": "↓↘→ + A/B/C"},
        {"name": "灵光弹 (3/6发散射)", "input": "↓↓ + B/A"},
        {"name": "灵光上勾拳", "input": "↓↑ + B/A"},
        {"name": "灵光连打拳", "input": "连按 B×3 / A×3"},
        {"name": "修之拳 (红血超杀)", "input": "→↓→ + A"},
    ],
    1: [
        {"name": "蔷薇投掷", "input": "↓↘→ + B/A"},
        {"name": "风华圆舞阵", "input": "A+B"},
        {"name": "魔界植物召唤", "input": "↓↓ + C/B/A"},
        {"name": "蔷薇旋风 (6花瓣)", "input": "↓↑ + B/A"},
        {"name": "妖狐乱舞 (红血超杀)", "input": "↓→↓ + A"},
    ],
    2: [
        {"name": "灵剑连斩", "input": "A+B"},
        {"name": "灵剑突刺", "input": "↓↘→ + B/A"},
        {"name": "次元刀·地裂斩", "input": "↓↓ + C/B/A"},
        {"name": "灵力手里剑 (3向)", "input": "↓↑ + B/A"},
        {"name": "次元刀·大斩 (红血超杀)", "input": "↓↓→ + A"},
    ],
    3: [
        {"name": "百裂拳连打", "input": "连按 B×3 / A×3"},
        {"name": "灵丸 (8级蓄力)", "input": "↓↘→ + A/B/C"},
        {"name": "灵光霰弹 (连打)", "input": "↓↓ + A/B/C"},
        {"name": "空中灵丸", "input": "空中 ↓↘→ + B/A"},
        {"name": "灵光波动乱舞 (红血超杀)", "input": "→↓→ + A"},
    ],
    4: [
        {"name": "残像疾步", "input": "→→→→"},
        {"name": "邪王炎杀剑", "input": "A+B"},
        {"name": "炼狱焦", "input": "↓↘→ + B/A"},
        {"name": "居合挑空跃击", "input": "↓↓ + B/A"},
        {"name": "邪王炎杀黑龙波 (红血超杀)", "input": "↓→↓→ + A/B"},
    ],
    5: [
        {"name": "裂蹴拳连踢", "input": "A+B"},
        {"name": "气钢当身反击", "input": "↓↓ + B/A"},
        {"name": "裂蹴红球波 (可踢)", "input": "↓↘→ + A/B/C"},
        {"name": "空中裂蹴红球波", "input": "空中 ↓↘→ + A/B/C"},
        {"name": "圣光气弹 (红血超杀)", "input": "↓↓→ + A/B/C"},
    ],
    6: [
        {"name": "修罗旋风拳", "input": "↓↘→ + B/A"},
        {"name": "双重修罗旋风拳", "input": "↓↑ + B/A"},
        {"name": "驭风升空 / 急降", "input": "↑↑ / 空中 ↓↓"},
        {"name": "暴风龙卷 (红血超杀)", "input": "↓↓ + A/B (红血)"},
    ],
    7: [
        {"name": "弧线影滑踢", "input": "↓↘→ + B/A"},
        {"name": "暗抚·遥控影之手", "input": "↓↓ + C/B/A"},
        {"name": "亚空间瞬移", "input": "↓↑ + C/B/A"},
        {"name": "空中影爪急袭", "input": "空中 ↓↘→ + B/A"},
        {"name": "里男空间·时停 (红血超杀)", "input": "A+B (红血)"},
    ],
    8: [
        {"name": "放射骨刃护体", "input": "A+B"},
        {"name": "触手变形突刺", "input": "↓↓ + C/B/A"},
        {"name": "浮空变形剑突袭", "input": "↓↘→ + B/A"},
        {"name": "诱饵分身瞬移", "input": "↓↑ + C/B/A"},
        {"name": "旋风电锯刀轮 (红血超杀)", "input": "→↓→↓ + A"},
    ],
    9: [
        {"name": "醉拳连打", "input": "连按 B×3 / A×3"},
        {"name": "妖气炼成弹 (8级蓄力)", "input": "↓↘→ + A/B/C"},
        {"name": "醉步铁山靠", "input": "A+B"},
        {"name": "醉步切线闪避", "input": "↓↓ + A/B"},
        {"name": "醉步升空连踢 (红血超杀)", "input": "↓→↗ + A"},
    ],
    10: [
        {"name": "爆冲铁山靠", "input": "↓↘→ + B/A"},
        {"name": "弹指气功弹", "input": "↓↓ + A/B"},
        {"name": "喝声气浪", "input": "A+B"},
        {"name": "空中陨石急降", "input": "空中 ↓↓ + B/A"},
        {"name": "100% 霸气爆发 (红血超杀)", "input": "↓→↓ + A"},
    ],
}

# Pure in-memory cache keyed by (rom_crc32, slot) -> decoded bundle (NEVER persisted to disk!)
_VANILLA_CACHE: dict[tuple[str, int], dict[str, Any]] = {}


def is_vanilla_frame_name(fname: str) -> bool:
    return isinstance(fname, str) and fname.startswith(VANILLA_FRAME_PREFIX) and fname[len(VANILLA_FRAME_PREFIX):].isdigit()


def vanilla_frame_slot_index(fname: str) -> int:
    return int(fname[len(VANILLA_FRAME_PREFIX):])


def make_vanilla_frame_name(meta_slot: int) -> str:
    return f"{VANILLA_FRAME_PREFIX}{int(meta_slot):03d}"


def decode_meta_sprite_slot(
    rom_bytes: bytes,
    bank_addr: int,
    meta_addr: int,
    meta_end: int,
    slot_idx: int,
    *,
    y_offset_rom: int = 2,
) -> np.ndarray:
    """Bit-exact Treasure 1994 Meta-Sprite decoder (matches FUN_00001e24 + FUN_00001e72):
    supports 1..4 chained DMA chunks and piece-level H/V flipping onto the 112x112 studio canvas.
    """
    first_off = struct.unpack_from(">H", rom_bytes, meta_addr)[0]
    n_slots = first_off // 2
    if slot_idx < 0 or slot_idx >= n_slots:
        return np.zeros((CANVAS_H, CANVAS_W), dtype=np.uint8)
    off = struct.unpack_from(">H", rom_bytes, meta_addr + slot_idx * 2)[0]
    if off < first_off or meta_addr + off + 4 > meta_end:
        return np.zeros((CANVAS_H, CANVAS_W), dtype=np.uint8)

    p = meta_addr + off
    vram: dict[int, bytes] = {}
    for _ in range(4):
        if p + 4 > meta_end:
            break
        w0, b_voff, b_cnt = struct.unpack_from(">HBB", rom_bytes, p)
        p += 4
        start_tile = w0 & 0x7FFF
        for ti in range(b_cnt):
            to = bank_addr + (start_tile + ti) * 32
            if to + 32 <= len(rom_bytes):
                vram[(b_voff + ti) & 0xFF] = rom_bytes[to : to + 32]
        if w0 & 0x8000:
            break

    canvas = np.zeros((CANVAS_H, CANVAS_W), dtype=np.uint8)
    for _ in range(40):
        if p + 4 > meta_end:
            break
        b0, b1, b2, b3 = rom_bytes[p : p + 4]
        p += 4
        is_last = (b0 & 0x80) != 0
        if b0 == 0x80 and b1 == 0 and b2 == 0 and b3 == 0:
            break
        cx_rel = (b0 & 0x7F) - 0x40
        cy_ctr = b1 - y_offset_rom
        tw = ((b2 >> 2) & 3) + 1
        th = (b2 & 3) + 1
        hflip = (b2 & 0x10) != 0
        vflip = (b2 & 0x20) != 0
        x0 = CANVAS_CENTER_X + cx_rel - tw * 4
        y0 = cy_ctr - th * 4

        blk = np.zeros((th * 8, tw * 8), dtype=np.uint8)
        for tx in range(tw):
            for ty in range(th):
                td = vram.get((b3 + tx * th + ty) & 0xFF)
                if td is None:
                    continue
                for r in range(8):
                    row_off = ty * 8 + r
                    col_base = tx * 8
                    b_off = r * 4
                    for c in range(4):
                        byte = td[b_off + c]
                        blk[row_off, col_base + c * 2] = (byte >> 4) & 0xF
                        blk[row_off, col_base + c * 2 + 1] = byte & 0xF

        if hflip:
            blk = blk[:, ::-1]
        if vflip:
            blk = blk[::-1, :]

        # MD Hardware SAT draws earlier pieces on top of later pieces
        sy0 = max(0, -y0)
        sy1 = min(th * 8, CANVAS_H - y0)
        sx0 = max(0, -x0)
        sx1 = min(tw * 8, CANVAS_W - x0)
        if sy0 < sy1 and sx0 < sx1:
            sub_blk = blk[sy0:sy1, sx0:sx1]
            dst_view = canvas[y0 + sy0 : y0 + sy1, x0 + sx0 : x0 + sx1]
            mask = (sub_blk != 0) & (dst_view == 0)
            dst_view[mask] = sub_blk[mask]

        if is_last:
            break
    return canvas


def parse_fighter_physics(rom_bytes: bytes, slot: int) -> dict[str, Any]:
    """Parse Treasure's per-fighter 30-byte `tbl90` physics table + init dizzy & weight."""
    sinfo = ROM_FIGHTER_SLOTS[int(slot)]
    ia = sinfo["init_addr"]
    t90 = sinfo["orig_tbl90"]

    dizzy = 48
    if struct.unpack_from(">H", rom_bytes, ia + 0x36)[0] == 0x3B7C:
        dizzy = int(struct.unpack_from(">H", rom_bytes, ia + 0x38)[0])
    weight = 6
    if struct.unpack_from(">H", rom_bytes, ia + 0x42)[0] == 0x3B7C:
        weight = int(struct.unpack_from(">H", rom_bytes, ia + 0x44)[0])

    walk_vx, jump_vy, gravity, jump_vx, dash_accel, dash_decel, dash_vx = struct.unpack_from(">7i", rom_bytes, t90)
    dash_param = struct.unpack_from(">H", rom_bytes, t90 + 28)[0]

    return {
        "dizzy_threshold": dizzy,
        "weight": weight,
        "walk_speed": round(walk_vx / 65536.0, 6),
        "jump_velocity": round(abs(jump_vy) / 65536.0, 6),
        "gravity": round(gravity / 65536.0, 6),
        "air_speed": round(jump_vx / 65536.0, 6),
        "dash_accel": round(dash_accel / 65536.0, 6),
        "dash_decel": round(dash_decel / 65536.0, 6),
        "dash_impulse": round(dash_vx / 65536.0, 6),
        "dash_param": int(dash_param),
    }


def serialize_fighter_tbl90(physics: dict[str, Any], orig_rom: bytes, slot: int) -> bytes:
    """Serialize edited physics dict back into exact 30-byte big-endian Treasure `tbl90` format."""
    base = parse_fighter_physics(orig_rom, slot)
    merged = {**base, **(physics or {})}

    def _f16(v: float, lo: float, hi: float) -> int:
        clamped = max(lo, min(hi, float(v)))
        return int(round(clamped * 65536.0))

    walk_vx = _f16(merged["walk_speed"], 0.4, 5.0)
    jump_vy = -_f16(abs(float(merged["jump_velocity"])), 2.5, 10.0)
    gravity = _f16(merged["gravity"], 0.08, 0.75)
    jump_vx = _f16(merged["air_speed"], 0.5, 5.0)
    dash_accel = _f16(merged["dash_accel"], 0.005, 0.25)
    dash_decel = _f16(merged["dash_decel"], 0.02, 0.6)
    dash_vx = _f16(merged["dash_impulse"], 0.2, 4.0)
    dash_param = max(8, min(120, int(merged.get("dash_param", base["dash_param"]))))
    return struct.pack(">7iH", walk_vx, jump_vy, gravity, jump_vx, dash_accel, dash_decel, dash_vx, dash_param)


# Verified 1994 Z80 Voice Descriptor Table base (`vc = 0x06` sits at `0x0380A8`, stride 8 bytes)
Z80_VOICE_DESC_BASE = 0x0380A8
_VANILLA_VOICE_ROLE_BY_TAIL: dict[str, tuple[str, str]] = {
    "14018000": ("普攻 / 气合短喊", "轻重攻 / 挥击 / 气合"),
    "14c18000": ("必杀技喊招", "原版必杀技出招"),
    "14c14000": ("受击 / 蓄势语音", "受击 / 击飞 / 蓄势"),
    "14c1c000": ("超必杀 / 胜利高优", "超必杀 / 爆发 / 胜利"),
}


def decode_vanilla_voice_clip(rom_bytes: bytes, voice_code: int, slot_idx: int = 0) -> dict[str, Any]:
    """Decode one official 1994 Z80 4-bit DPCM voice clip strictly in volatile RAM (never written to disk!)."""
    vc = int(voice_code)
    desc_off = Z80_VOICE_DESC_BASE + (vc - 6) * 8
    if desc_off < 0 or desc_off + 8 > len(rom_bytes):
        return {
            "slot": slot_idx,
            "voice_code": vc,
            "code": f"0x{vc:02X}",
            "name": f"原版语音 #{slot_idx + 1}",
            "trigger": "原版 ROM 触发",
            "role_tag": "原版语音",
            "tail_bytes": b"\x14\xC1\x80\x00",
            "bytes": 0,
            "duration_s": 0.0,
            "peaks": [0.0] * 48,
            "dpcm_bytes": b"",
        }
    bank_hi = struct.unpack_from(">H", rom_bytes, desc_off)[0]
    dir_ptr = struct.unpack_from("<H", rom_bytes, desc_off + 2)[0]
    tail = bytes(rom_bytes[desc_off + 4 : desc_off + 8])
    bank_base = int(bank_hi) << 8
    dir_off = bank_base + (int(dir_ptr) - 0x8000)
    dpcm_bytes = b""
    if 0 <= dir_off and dir_off + 4 <= len(rom_bytes):
        z_addr, d_len = struct.unpack_from("<HH", rom_bytes, dir_off)
        data_off = bank_base + (int(z_addr) - 0x8000)
        if 0 <= data_off and d_len > 0 and data_off + d_len <= len(rom_bytes):
            dpcm_bytes = bytes(rom_bytes[data_off : data_off + d_len])
    pcm = decode_dpcm_4bit(dpcm_bytes) if dpcm_bytes else np.zeros(0, dtype=np.float32)
    peaks = compute_waveform_peaks(pcm, 48) if len(pcm) else [0.0] * 48
    role_tag, trigger_desc = _VANILLA_VOICE_ROLE_BY_TAIL.get(tail.hex(), ("原版语音", "原版 ROM 触发"))
    return {
        "slot": slot_idx,
        "voice_code": vc,
        "code": f"0x{vc:02X}",
        "name": f"原版轨 #{slot_idx + 1} · {role_tag}",
        "trigger": f"{trigger_desc} (Z80 0x{vc:02X})",
        "role_tag": role_tag,
        "tail_bytes": tail,
        "bytes": len(dpcm_bytes),
        "duration_s": round(len(dpcm_bytes) / 4000.0, 2),
        "peaks": peaks,
        "dpcm_bytes": dpcm_bytes,
    }


def _decode_vanilla_kanji(rom_bytes: bytes, slot: int) -> np.ndarray:
    """Decode the fighter's 32x16 HUD nameplate live from the player's official ROM."""
    sinfo = ROM_FIGHTER_SLOTS[int(slot)]
    name_ent_off = HUD_NAME_TABLE_ADDR + int(slot) * 8
    g0, g1 = struct.unpack_from(">HH", rom_bytes, name_ent_off)
    if g0 > 0 and HUD_FONT_BASE_ADDR + g0 * 0x80 + 128 <= len(rom_bytes):
        left = decode_col_major_4bpp(rom_bytes[HUD_FONT_BASE_ADDR + g0 * 0x80 : HUD_FONT_BASE_ADDR + g0 * 0x80 + 128], 2, 2)
        if g1 > 0 and g1 != 0xFFFF and HUD_FONT_BASE_ADDR + g1 * 0x80 + 128 <= len(rom_bytes):
            right = decode_col_major_4bpp(rom_bytes[HUD_FONT_BASE_ADDR + g1 * 0x80 : HUD_FONT_BASE_ADDR + g1 * 0x80 + 128], 2, 2)
        else:
            right = np.zeros((16, 16), dtype=np.uint8)
        return np.concatenate([left, right], axis=1)
    k_addr = sinfo["kanji_addr"]
    if k_addr + 256 <= len(rom_bytes):
        return decode_col_major_4bpp(rom_bytes[k_addr : k_addr + 256], 4, 2)
    return np.zeros((16, 32), dtype=np.uint8)


def _build_fighter_skill_anim_choices(anims: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Build curated per-fighter animation choices safe to bind to custom modular skills."""
    out: list[dict[str, Any]] = []
    preferred_ids = list(range(160, 178)) + [128, 129, 130, 131, 132, 134, 144, 148, 149, 184]
    seen: set[int] = set()
    for aid in preferred_ids:
        frames = anims.get(str(aid))
        if not frames or aid in seen:
            continue
        seen.add(aid)
        meta = ANIM_META_BY_ID.get(aid)
        if meta and aid < 160:
            lbl = f"#{aid} {meta['name']}"
        elif aid >= 160:
            lbl = f"#{aid} 原版必杀动作 0x{aid:02X} ({len(frames)}帧)"
        else:
            lbl = f"#{aid} 动作 0x{aid:02X} ({len(frames)}帧)"
        out.append({"id": aid, "label": lbl})
    return out


def get_vanilla_fighter_bundle(slot: int, base_rom_path: str | None = None) -> dict[str, Any]:
    """Decode & cache (strictly in volatile RAM!) one of the 11 official fighters from the player's ROM."""
    sl = int(slot)
    if sl not in ROM_FIGHTER_SLOTS:
        raise ValueError(f"无效的原版角色槽位: {sl}（须为 0..10）")
    rom_info = verify_official_rom(base_rom_path)
    crc = rom_info["crc32"]
    cache_key = (crc, sl)
    if cache_key in _VANILLA_CACHE:
        return _VANILLA_CACHE[cache_key]

    rom: bytes = rom_info["bytes"]
    sinfo = ROM_FIGHTER_SLOTS[sl]

    # 1. 4P CRAM Palettes
    pal_a = sinfo["pal_addr"]
    palettes = {
        "p1": snap_palette(decode_cram_palette(rom[pal_a : pal_a + 32])),
        "p2": snap_palette(decode_cram_palette(rom[pal_a + 32 : pal_a + 64])),
        "p3": snap_palette(decode_cram_palette(rom[pal_a + 64 : pal_a + 96])),
        "p4": snap_palette(decode_cram_palette(rom[pal_a + 96 : pal_a + 128])),
    }

    # 2. HUD Portrait & Kanji
    p_addr = sinfo["portrait_addr"]
    portrait = decode_col_major_4bpp(rom[p_addr : p_addr + 512], 4, 4)
    kanji = _decode_vanilla_kanji(rom, sl)

    # 3. Animation & Hitbox tables
    parsed_anim = parse_animation_table(rom, base=sinfo["orig_anim"], end=sinfo["orig_hbox"])
    hitboxes = parse_fighter_hitbox_table(rom, base=sinfo["orig_hbox"], end=sinfo["pal_addr"])

    # 4. All Meta-Sprite slots decoded in memory
    first_meta = struct.unpack_from(">H", rom, sinfo["orig_meta"])[0]
    n_meta = first_meta // 2
    frames: dict[str, np.ndarray] = {}
    frames_meta: dict[str, dict[str, Any]] = {}
    slot_to_frame: dict[str, str] = {}
    for ms in range(n_meta):
        fname = make_vanilla_frame_name(ms)
        arr = decode_meta_sprite_slot(rom, sinfo["bank_addr"], sinfo["orig_meta"], sinfo["orig_anim"], ms)
        frames[fname] = arr
        slot_to_frame[str(ms)] = fname
        diag = analyze_frame_vdp(arr)
        frames_meta[fname] = {
            "air": False,
            "tiles": diag["tiles"],
            "pieces": diag["pieces"],
            "edge_clipped": diag["edge_clipped"],
            "foot_y": diag["foot_y"],
            "bbox": diag["bbox"],
            "rom_virtual": True,
        }

    physics = parse_fighter_physics(rom, sl)
    skill_anim_choices = _build_fighter_skill_anim_choices(parsed_anim["anims"])
    native_voices = [
        decode_vanilla_voice_clip(rom, vc, idx)
        for idx, vc in enumerate(sinfo["voice_codes"])
    ]

    # Pick representative frames for phantom clone FX synthesis (never written to disk!)
    def _anim_first_frame(aids: tuple[int, ...]) -> np.ndarray:
        for aid in aids:
            fl = parsed_anim["anims"].get(str(aid))
            if fl:
                hb_i = int(fl[0].get("hb_slot", 1))
                ms = hitboxes[hb_i]["meta_slot"] if 0 <= hb_i < len(hitboxes) else 1
                fn = make_vanilla_frame_name(ms)
                if fn in frames and np.any(frames[fn] > 0):
                    return frames[fn]
        return frames.get(make_vanilla_frame_name(1), np.zeros((CANVAS_H, CANVAS_W), dtype=np.uint8))

    clone_pose_frames = {
        "idle_1": _anim_first_frame((0,)),
        "proj_gather": _anim_first_frame((164, 166, 160, 130, 0)),
        "proj_fire": _anim_first_frame((164, 165, 130, 128, 0)),
        "dash_lean": _anim_first_frame((11, 131, 5, 0)),
    }

    bundle = {
        "rom_crc32": crc,
        "slot": sl,
        "rom_idx": sinfo["rom_idx"],
        "ram_char_id": sinfo["ram_char_id"],
        "char_id": sinfo["char_id"],
        "name_zh": sinfo["name_zh"],
        "name_en": sinfo["name_en"],
        "n_meta": n_meta,
        "n_anims": parsed_anim["n_anims"],
        "n_hitboxes": len(hitboxes),
        "palettes": palettes,
        "portrait": portrait,
        "kanji": kanji,
        "animations": parsed_anim["anims"],
        "hitboxes": hitboxes,
        "slot_to_frame": slot_to_frame,
        "frames": frames,
        "frames_meta": frames_meta,
        "physics": physics,
        "voice_codes": list(sinfo["voice_codes"]),
        "voices": native_voices,
        "skill_anim_choices": skill_anim_choices,
        "native_moves": VANILLA_NATIVE_MOVES.get(sl, []),
        "clone_pose_frames": clone_pose_frames,
    }
    _VANILLA_CACHE[cache_key] = bundle
    return bundle


def list_vanilla_fighters_catalog(base_rom_path: str | None = None) -> list[dict[str, Any]]:
    """Return lightweight metadata catalog for all 11 official fighters (safe even before ROM is loaded)."""
    rom_ok = False
    rom_bytes: bytes | None = None
    try:
        rinfo = verify_official_rom(base_rom_path)
        rom_bytes = rinfo["bytes"]
        rom_ok = True
    except Exception:
        pass

    out: list[dict[str, Any]] = []
    for sl in range(11):
        sinfo = ROM_FIGHTER_SLOTS[sl]
        entry: dict[str, Any] = {
            "slot": sl,
            "rom_idx": sinfo["rom_idx"],
            "ram_char_id": sinfo["ram_char_id"],
            "name_zh": sinfo["name_zh"],
            "name_en": sinfo["name_en"],
            "voice_count": len(sinfo["voice_codes"]),
            "native_moves": VANILLA_NATIVE_MOVES.get(sl, []),
        }
        if rom_ok and rom_bytes is not None:
            phys = parse_fighter_physics(rom_bytes, sl)
            entry["physics"] = phys
            entry["n_meta"] = struct.unpack_from(">H", rom_bytes, sinfo["orig_meta"])[0] // 2
            entry["n_hitboxes"] = struct.unpack_from(">H", rom_bytes, sinfo["orig_hbox"] + 2)[0] // 4
        out.append(entry)
    return out


def pad_native_voice_codes_to_8(slot: int) -> list[int]:
    """Map the 8 modular skill voice slots (0..7) cleanly onto the official fighter's own native Z80 voice codes."""
    raw = list(ROM_FIGHTER_SLOTS[int(slot)]["voice_codes"])
    if not raw:
        return list(range(0x06, 0x0E))
    out: list[int] = []
    for i in range(8):
        out.append(int(raw[i % len(raw)]))
    return out
