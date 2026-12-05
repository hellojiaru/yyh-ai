# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Exact Binary Parser & Serializer for Treasure's 1994 Animation & Hitbox Tables.

Verified directly against Yu Yu Hakusho: Makyou Toitsusen (Japan MD ROM, CRC32 71CEAC6F):

1. Animation Script Table (Yusuke base 0x0C4EEA..0x0C5D9A, pointer @ 0x012838):
   - Table starts with N big-endian u16 relative byte offsets (N = first_off // 2, 192 entries for Yusuke).
   - Each animation is a sequence of 8-byte entries:
       [0] dur      : ticks to hold this keyframe (1..127, or 0xFF hold-until-release)
       [1] hb_slot  : index into Fighter Hitbox Table (which in turn selects meta_slot + collision boxes!)
       [2] b2_flags : bit7 (0x80)=end/loop, bit4 (0x10)=active attack swing, bit2 (0x04)=crouching
       [3] b3_cancel: cancelability & state mask (0x0B neutral, 0x08/0x0A cancelable normal, 0x00 locked special)
       [4] b4_sfx   : swing/event/SFX trigger byte
       [5] b5_extra : extra script byte
       [6] dx_raw   : signed X draw offset + 0x80
       [7] dy_raw   : signed Y draw offset + 0xA0 (-16 => 0x90 grounded)

2. Fighter Hitbox Table (Yusuke base 0x0C5DAA..0x0C695A, pointer @ 0x012840):
   - Table starts with M 4-byte headers (M = first_data_off // 4, 181 entries for Yusuke):
       byte 0: flg       (bit6=0x40 AttackBox+4B hdr, bit5=0x20 Guard/ProxBox, bit4=0x10 Hurtboxes, bit3=0x08 Pushbox)
       byte 1: meta_slot (sprite slot index 0..155 in Meta-Sprite Table)
       u16   : rel_off   (byte offset from table base to variable-length box payload)
   - Payload layout (strictly in flag bit order 0x40 -> 0x20 -> 0x10 -> 0x08):
       - If flg & 0x40: 4B attack header [damage, chip_stun, hit_prop, hit_flag] + 4B box list (bit7 on b0 ends list)
       - If flg & 0x20: 4B guard/proximity box list (bit7 on b0 ends list)
       - If flg & 0x10: 4B hurtbox list (typically 1..3 boxes: head, torso, legs; bit7 on b0 ends list)
       - If flg & 0x08: 1 single 4B pushbox [hw, cx+0x80, hh, cy+0x80]
   - Box coordinate mapping onto 112x112 Studio Canvas (center X=56, ground baseline Y=78):
       hw = b0 & 0x7F,  cx = b1 - 0x80,  hh = b2,  cy = b3 - 0x90
"""
from __future__ import annotations

import struct
from typing import Any

# Yusuke / Slot-4 ROM Addresses (Japan MD ROM)
YUSUKE_META_ADDR = 0x000C3ECA
YUSUKE_ANIM_ADDR = 0x000C4EEA
YUSUKE_ANIM_END = 0x000C5D9A
YUSUKE_HBOX_ADDR = 0x000C5DAA
YUSUKE_HBOX_END = 0x000C695A
YUSUKE_PAL_ADDR = 0x000C695A

# 100% real-BizHawk-verified animation catalog for Yusuke/Template fighter (Japan MD ROM)
ANIM_CATALOG: list[dict[str, Any]] = [
    {"id": 0,   "group": "移动/基础", "name": "站立待机 (Idle)",              "input": "中立"},
    {"id": 5,   "group": "移动/基础", "name": "前进/后退行走 (Walk)",         "input": "→ / ←"},
    {"id": 3,   "group": "移动/基础", "name": "站立转身 (Turn Around)",       "input": "反向"},
    {"id": 1,   "group": "移动/基础", "name": "下蹲过渡 (Crouch In)",         "input": "↓"},
    {"id": 2,   "group": "移动/基础", "name": "下蹲待机 (Crouch)",            "input": "↓ 保持"},
    {"id": 4,   "group": "移动/基础", "name": "蹲下转身 (Crouch Turn)",       "input": "↓ 反向"},
    {"id": 9,   "group": "移动/基础", "name": "站立防御 (Stand Guard)",       "input": "C"},
    {"id": 10,  "group": "移动/基础", "name": "蹲下防御 (Crouch Guard)",      "input": "↓+C"},
    {"id": 11,  "group": "移动/基础", "name": "前冲疾跑 (Forward Dash)",      "input": "→→ / Z"},
    {"id": 12,  "group": "移动/基础", "name": "后撤急退 (Backdash)",          "input": "←← / X"},
    {"id": 13,  "group": "移动/基础", "name": "起跳预蹲 (Pre-Jump)",          "input": "↑ 起步"},
    {"id": 8,   "group": "移动/基础", "name": "垂直跳跃 (Neutral Jump)",      "input": "↑"},
    {"id": 6,   "group": "移动/基础", "name": "前跳翻滚 (Forward Jump)",      "input": "↗"},
    {"id": 7,   "group": "移动/基础", "name": "后跳翻滚 (Back Jump)",         "input": "↖"},
    {"id": 14,  "group": "移动/基础", "name": "落地缓冲 (Landing)",           "input": "着地"},
    {"id": 15,  "group": "移动/基础", "name": "换线跃迁 (Lane Switch)",       "input": "Y"},
    {"id": 19,  "group": "移动/基础", "name": "坐地蓄气 (Spirit Charge)",     "input": "按住蓄气"},
    {"id": 17,  "group": "移动/基础", "name": "开场入场 (Round Intro)",       "input": "开局"},
    {"id": 20,  "group": "移动/基础", "name": "挑衅/胜利姿态 (Taunt/Win)",    "input": "A+B+C / 胜利"},
    {"id": 128, "group": "普通攻击", "name": "站立轻攻击 (5B Light)",         "input": "B"},
    {"id": 130, "group": "普通攻击", "name": "站立重攻击 (5A Heavy)",         "input": "A"},
    {"id": 129, "group": "普通攻击", "name": "近身二段重击 (5A Multi)",       "input": "近身连击 A"},
    {"id": 131, "group": "普通攻击", "name": "前重踢/突进技 (→+A Kick)",     "input": "→+A"},
    {"id": 132, "group": "普通攻击", "name": "蹲下轻攻击 (2B Low Light)",     "input": "↓+B"},
    {"id": 134, "group": "普通攻击", "name": "蹲下重扫腿 (2A Low Sweep)",     "input": "↓+A"},
    {"id": 144, "group": "普通攻击", "name": "空中轻攻击 (jB Air Light)",     "input": "空中 B"},
    {"id": 149, "group": "普通攻击", "name": "空中重攻击 (jA Air Heavy)",     "input": "空中 A"},
    {"id": 148, "group": "普通攻击", "name": "空中飞踢 (jA Air Kick)",        "input": "斜跳 A"},
    {"id": 184, "group": "普通攻击", "name": "近身投技 (Throw)",              "input": "近身 →+A"},
    {"id": 160, "group": "必杀/超必杀", "name": "必杀① 连打突进·轻 (Mash B)",   "input": "连按 B"},
    {"id": 161, "group": "必杀/超必杀", "name": "必杀① 连打突进·快 (Mash A)",   "input": "连按 A"},
    {"id": 162, "group": "必杀/超必杀", "name": "连招派生重击 (Combo Heavy)",   "input": "连段派生"},
    {"id": 164, "group": "必杀/超必杀", "name": "必杀② 地面波动 (236+B)",       "input": "↓↘→ + B"},
    {"id": 172, "group": "必杀/超必杀", "name": "必杀③ 空中斜向弹幕 (空236+B)", "input": "空中 ↓↘→+B"},
    {"id": 166, "group": "必杀/超必杀", "name": "必杀④ 定点天雷/落柱 (22+B)",   "input": "↓↓ + B"},
    {"id": 165, "group": "必杀/超必杀", "name": "必杀⑤ 瞬身夹击 (236+A)",       "input": "↓↘→ + A"},
    {"id": 167, "group": "必杀/超必杀", "name": "必杀⑥ 分身融合再生 (22+A)",    "input": "↓↓ + A"},
    {"id": 170, "group": "必杀/超必杀", "name": "★ 终极超必杀 (626+A)",         "input": "→↓↘ + A"},
    {"id": 32,  "group": "受击/状态", "name": "站立轻受击 (Hit Light)",       "input": "受击"},
    {"id": 33,  "group": "受击/状态", "name": "站立重受击 (Hit Heavy)",       "input": "受击"},
    {"id": 34,  "group": "受击/状态", "name": "蹲下受击 (Hit Crouch)",        "input": "受击"},
    {"id": 44,  "group": "受击/状态", "name": "站立防御硬直 (Blockstun)",     "input": "防住"},
    {"id": 45,  "group": "受击/状态", "name": "蹲下防御硬直 (Crouch Block)",  "input": "蹲防"},
    {"id": 36,  "group": "受击/状态", "name": "浮空击飞翻滚 (Air Launch)",    "input": "浮空"},
    {"id": 40,  "group": "受击/状态", "name": "击飞弹地 (Knockdown Bounce)",  "input": "吹飞"},
    {"id": 41,  "group": "受击/状态", "name": "平躺倒地 (Knockdown Flat)",    "input": "倒地"},
    {"id": 42,  "group": "受击/状态", "name": "倒地起身 (Wakeup)",            "input": "起身"},
    {"id": 43,  "group": "受击/状态", "name": "连段受击硬直 (Combo Stagger)", "input": "连受击"},
    {"id": 18,  "group": "受击/状态", "name": "眩晕状态 (Dizzy)",             "input": "打晕"},
]

ANIM_META_BY_ID = {item["id"]: item for item in ANIM_CATALOG}


def _read_box_list(buf: bytes, pos: int, limit: int) -> tuple[list[dict[str, int]], int]:
    boxes: list[dict[str, int]] = []
    while pos + 4 <= limit and len(boxes) < 8:
        b0, b1, b2, b3 = buf[pos : pos + 4]
        pos += 4
        boxes.append({
            "hw": int(b0 & 0x7F),
            "cx": int(b1) - 0x80,
            "hh": int(b2),
            "cy": int(b3) - 0x90,
        })
        if b0 & 0x80:
            break
    return boxes, pos


def _write_box_list(boxes: list[dict[str, int]]) -> bytes:
    out = bytearray()
    if not boxes:
        boxes = [{"hw": 8, "cx": 0, "hh": 8, "cy": -32}]
    for i, bx in enumerate(boxes):
        hw = max(0, min(127, int(bx["hw"])))
        if i == len(boxes) - 1:
            hw |= 0x80
        cx = max(0, min(255, int(bx["cx"]) + 0x80))
        hh = max(0, min(255, int(bx["hh"])))
        cy = max(0, min(255, int(bx["cy"]) + 0x90))
        out.extend([hw, cx, hh, cy])
    return bytes(out)


def parse_fighter_hitbox_table(rom_bytes: bytes, base: int = YUSUKE_HBOX_ADDR, end: int = YUSUKE_HBOX_END) -> list[dict[str, Any]]:
    """Parse all 181 entries of Treasure's Fighter Hitbox Table into structured JSON-friendly dicts."""
    tbl = rom_bytes[base:end]
    first_off = struct.unpack_from(">H", tbl, 2)[0]
    n_entries = first_off // 4
    entries: list[dict[str, Any]] = []

    for idx in range(n_entries):
        flg, meta_slot, off = struct.unpack_from(">BBH", tbl, idx * 4)
        rec: dict[str, Any] = {
            "id": idx,
            "flg": flg,
            "meta_slot": meta_slot,
            "attack_hdr": None,
            "attack_boxes": [],
            "guard_boxes": [],
            "hurtboxes": [],
            "pushbox": None,
        }
        if flg == 0 or off >= len(tbl):
            entries.append(rec)
            continue

        pos = off
        if flg & 0x40:
            if pos + 4 <= len(tbl):
                dmg, chip, prop, hflag = tbl[pos : pos + 4]
                rec["attack_hdr"] = {
                    "damage": int(dmg),
                    "chip_stun": int(chip),
                    "hit_prop": int(prop),
                    "hit_flag": int(hflag),
                }
                pos += 4
            rec["attack_boxes"], pos = _read_box_list(tbl, pos, len(tbl))
        if flg & 0x20:
            rec["guard_boxes"], pos = _read_box_list(tbl, pos, len(tbl))
        if flg & 0x10:
            rec["hurtboxes"], pos = _read_box_list(tbl, pos, len(tbl))
        if flg & 0x08 and pos + 4 <= len(tbl):
            b0, b1, b2, b3 = tbl[pos : pos + 4]
            rec["pushbox"] = {
                "hw": int(b0 & 0x7F),
                "cx": int(b1) - 0x80,
                "hh": int(b2),
                "cy": int(b3) - 0x90,
            }
            pos += 4
        entries.append(rec)
    return entries


def serialize_fighter_hitbox_table(entries: list[dict[str, Any]], max_bytes: int = 0x2000) -> bytes:
    """Serialize structured Fighter Hitbox entries back into exact Treasure binary format.
    Deduplicates identical payloads automatically to keep table compact (< 4 KB)."""
    n = len(entries)
    hdr_buf = bytearray(n * 4)
    payload_buf = bytearray()
    payload_cache: dict[bytes, int] = {}

    # Always reserve default neutral payload at offset n*4 so flg==0 entries point safely
    default_off = n * 4

    for idx, rec in enumerate(entries):
        meta_slot = max(0, min(255, int(rec.get("meta_slot", idx))))
        atk_boxes = rec.get("attack_boxes") or []
        grd_boxes = rec.get("guard_boxes") or []
        hrt_boxes = rec.get("hurtboxes") or []
        push = rec.get("pushbox")

        flg = 0
        chunk = bytearray()
        if atk_boxes:
            flg |= 0x40
            ah = rec.get("attack_hdr") or {"damage": 8, "chip_stun": 3, "hit_prop": 0x0C, "hit_flag": 0x10}
            chunk.extend([
                max(0, min(255, int(ah.get("damage", 8)))),
                max(0, min(255, int(ah.get("chip_stun", 3)))),
                max(0, min(255, int(ah.get("hit_prop", 0x0C)))),
                max(0, min(255, int(ah.get("hit_flag", 0x10)))),
            ])
            chunk.extend(_write_box_list(atk_boxes))
        if grd_boxes:
            flg |= 0x20
            chunk.extend(_write_box_list(grd_boxes))
        if hrt_boxes:
            flg |= 0x10
            chunk.extend(_write_box_list(hrt_boxes))
        if push is not None:
            flg |= 0x08
            chunk.extend([
                max(0, min(127, int(push.get("hw", 9)))),
                max(0, min(255, int(push.get("cx", 0)) + 0x80)),
                max(0, min(255, int(push.get("hh", 28)))),
                max(0, min(255, int(push.get("cy", -13)) + 0x90)),
            ])

        if flg == 0:
            off = default_off
        else:
            key = bytes(chunk)
            if key in payload_cache:
                off = payload_cache[key]
            else:
                off = n * 4 + len(payload_buf)
                payload_cache[key] = off
                payload_buf.extend(key)

        struct.pack_into(">BBH", hdr_buf, idx * 4, flg, meta_slot, off)

    if not payload_buf:
        payload_buf.extend(b"\x09\x80\x1C\x73")

    out = bytes(hdr_buf) + bytes(payload_buf)
    if len(out) > max_bytes:
        raise ValueError(f"Serialized fighter hitbox table ({len(out)}B) exceeds limit ({max_bytes}B)")
    return out


def parse_animation_table(
    rom_bytes: bytes,
    base: int = YUSUKE_ANIM_ADDR,
    end: int = YUSUKE_ANIM_END,
) -> dict[str, Any]:
    """Parse Treasure's Animation Script Table (0x0C4EEA..0x0C5D9A) into editable per-anim frame lists,
    preserving raw untouched anims cleanly for 100% ROM compatibility."""
    tbl = rom_bytes[base:end]
    first = struct.unpack_from(">H", tbl, 0)[0]
    n_anims = first // 2
    valid_offs = sorted(
        set(
            off
            for i in range(n_anims)
            if first <= (off := struct.unpack_from(">H", tbl, i * 2)[0]) < len(tbl)
        )
    )
    valid_offs.append(len(tbl))
    next_off_map = {valid_offs[i]: valid_offs[i + 1] for i in range(len(valid_offs) - 1)}

    anims: dict[str, list[dict[str, Any]]] = {}
    for aid in range(n_anims):
        off = struct.unpack_from(">H", tbl, aid * 2)[0]
        if off < first or off >= len(tbl):
            continue
        lim = next_off_map[off]
        frames: list[dict[str, Any]] = []
        pos = off
        while pos + 8 <= lim and len(frames) < 40:
            dur, hb_slot, b2, b3, b4, b5, dx_r, dy_r = tbl[pos : pos + 8]
            if dur == 0:
                break
            frames.append({
                "dur": int(dur),
                "hb_slot": int(hb_slot),
                "b2": int(b2),
                "b3": int(b3),
                "b4": int(b4),
                "b5": int(b5),
                "dx": int(dx_r) - 0x80,
                "dy": int(dy_r) - 0xA0,
            })
            pos += 8
            if b2 & 0x80:
                break
        if frames:
            anims[str(aid)] = frames

    return {"n_anims": n_anims, "anims": anims}


def build_anim_table_bytes(
    orig_rom_bytes: bytes,
    edited_anims: dict[str, list[dict[str, Any]]],
    *,
    base: int = YUSUKE_ANIM_ADDR,
    end: int = YUSUKE_ANIM_END,
    max_bytes: int = 0x3000,
    max_hb_slot: int = 254,
    voice_b4_remap: dict[int, int] | None = None,
) -> bytes:
    """Start from clean original animation table (preserving all obscure system/throw scripts)
    and append/redirect every studio-edited animation cleanly inside the relocated 12KB buffer.

    When `voice_b4_remap` is supplied (for Mods dynamically mounted on non-Slot-3 borrowed slots),
    every frame's `b4` voice-trigger byte in both the copied base scripts and `edited_anims` is
    remapped to the Mod's allocated free voice codes so vanilla Yusuke's voices (0x06..0x0D) stay untouched.
    """
    buf = bytearray(orig_rom_bytes[base:end])
    first_off = struct.unpack_from(">H", buf, 0)[0]
    n_anims = first_off // 2

    if voice_b4_remap:
        visited: set[int] = set()
        for aid in range(n_anims):
            off = struct.unpack_from(">H", buf, aid * 2)[0]
            if off < first_off or off >= len(buf) or off in visited:
                continue
            pos = off
            steps = 0
            while pos + 8 <= len(buf) and steps < 64:
                if pos in visited:
                    break
                visited.add(pos)
                dur = buf[pos]
                if dur == 0:
                    break
                b4 = buf[pos + 4]
                if b4 in voice_b4_remap:
                    buf[pos + 4] = voice_b4_remap[b4] & 0xFF
                b2 = buf[pos + 2]
                pos += 8
                steps += 1
                if b2 & 0x80:
                    break

    for aid_str, frames in sorted(edited_anims.items(), key=lambda kv: int(kv[0])):
        aid = int(aid_str)
        if aid < 0 or aid >= n_anims or not frames:
            continue
        rel_off = len(buf)
        struct.pack_into(">H", buf, aid * 2, rel_off)
        for idx, fr in enumerate(frames):
            dur = max(1, min(255, int(fr.get("dur", 4))))
            hb_slot = max(0, min(max_hb_slot, int(fr.get("hb_slot", 1))))
            b2 = int(fr.get("b2", 0)) & 0x7F
            if idx == len(frames) - 1:
                b2 |= 0x80
            b3 = int(fr.get("b3", 0)) & 0xFF
            b4 = int(fr.get("b4", 0)) & 0xFF
            if voice_b4_remap and b4 in voice_b4_remap:
                b4 = voice_b4_remap[b4] & 0xFF
            b5 = int(fr.get("b5", 0)) & 0xFF
            dx_b = max(0, min(255, int(fr.get("dx", 0)) + 0x80))
            dy_b = max(0, min(255, int(fr.get("dy", -16)) + 0xA0))
            buf.extend(bytes([dur, hb_slot, b2, b3, b4, b5, dx_b, dy_b]))

    # Borrowed-Slot Animation Safety Guard (Slots 0..10):
    # Some borrowed fighter slots (e.g., Slot 7 Itsuki's dash/command normal #135, Slot 6 Jin #78,
    # Slot 0/10 #185) trigger animation IDs that Slot 3 Yusuke's base table left as empty dummies
    # (dur=0, hb_slot=0). Alias known borrowed-slot moves to real attacks/throws and point every
    # remaining empty entry to a safe 1-frame non-zero fallback so no slot can ever hit hb_slot=0!
    def _is_valid_anim_entry(aid_chk: int) -> bool:
        if aid_chk < 0 or aid_chk >= n_anims:
            return False
        o = struct.unpack_from(">H", buf, aid_chk * 2)[0]
        return (first_off <= o) and (o + 8 <= len(buf)) and buf[o] > 0 and buf[o + 1] > 0

    borrowed_aliases: dict[int, tuple[int, ...]] = {
        133: (132, 128),        # 3B -> 2B crouch light / 5B
        135: (131, 130, 128),   # Slot 7 (Itsuki) dash/forward normal -> ->A / 5A / 5B
        145: (148, 149),        # Alt air normal -> jB / jA
        146: (149, 148),
        147: (149, 148),
        163: (149, 172, 148),   # Alt air special -> jA / air barrage
        165: (164, 160),
        167: (166, 164),
        168: (160, 130),
        169: (166, 160),
        171: (164, 130),
        173: (166, 164),
        174: (160, 130),
        175: (166, 164),
        176: (164, 160),
        177: (166, 160),
        185: (184, 130),        # Slot 0/10 alt throw -> throw #184
    }
    safe_idle_off: int | None = None
    for aid in range(n_anims):
        if _is_valid_anim_entry(aid):
            continue
        aliased = False
        for cand in borrowed_aliases.get(aid, ()):
            if _is_valid_anim_entry(cand):
                cand_off = struct.unpack_from(">H", buf, cand * 2)[0]
                struct.pack_into(">H", buf, aid * 2, cand_off)
                aliased = True
                break
        if not aliased:
            if safe_idle_off is None:
                safe_idle_off = len(buf)
                # Safe 2-tick single-frame idle fallback (dur=2, hb_slot=1, b2=0x80 terminator, dx=0, dy=-16)
                buf.extend(bytes([2, 1, 0x80, 0x00, 0x00, 0x00, 0x80, 0x90]))
            struct.pack_into(">H", buf, aid * 2, safe_idle_off)

    if len(buf) > max_bytes:
        raise ValueError(f"Relocated animation table ({len(buf)}B) exceeds limit ({max_bytes}B)")
    return bytes(buf)
