"""YL42 Binary Codec, Bit-Exact FNV-1a Hasher, Vanilla/Custom Fighter Decoders & Image Toolkit.

Pure Python + Pillow + NumPy (zero OpenCV dependency) so it runs identically in dev Python
and portable runtime environments.
"""
from __future__ import annotations

import collections
import io
import json
import math
import struct
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageEnhance

from character_studio.md_vdp import (
    CANVAS_H,
    CANVAS_W,
    decode_col_major_4bpp,
    decode_cram_palette,
    indexed_to_rgba,
    pack_frame_to_treasure_vdp,
    snap_palette,
)
from character_studio.mod_patcher import ROM_FIGHTER_SLOTS, verify_official_rom
from character_studio.project_io import DEFAULT_P1_PALETTE, load_frame_npy, load_project_json
from character_studio.treasure_tables import ANIM_META_BY_ID, parse_animation_table
from character_studio.vanilla_decoder import (
    get_vanilla_fighter_bundle,
    is_vanilla_frame_name,
    vanilla_frame_slot_index,
)

from . import CHAR_MODS_DIR, CHAR_STUDIO_PROJECTS_DIR

YL42_MAGIC = b"YL42"
YL42_SKIN_MAGIC = b"YS42"
YL42_SKIN_FLAG = 2
YL42_HDR_FMT = "<4sIIIII"
YL42_HDR_SIZE = struct.calcsize(YL42_HDR_FMT)  # 24 bytes
YL42_POSE_FMT = "<QQHHHHffffffff"
YL42_POSE_SIZE = struct.calcsize(YL42_POSE_FMT)  # 56 bytes
CUSTOM_CHAR_BANK_SENTINEL = 0xFFFFFFFF

VANILLA_FIGHTERS: list[dict[str, Any]] = [
    {"slug": "genkai",       "slot": 0,  "rom_idx": 1,  "bank_addr": 0x000E0000, "name_zh": "幻海",     "name_en": "Genkai",       "portrait_id": 1},
    {"slug": "kurama",       "slot": 1,  "rom_idx": 2,  "bank_addr": 0x00100000, "name_zh": "藏马",     "name_en": "Kurama",       "portrait_id": 2},
    {"slug": "kuwabara",     "slot": 2,  "rom_idx": 3,  "bank_addr": 0x00120000, "name_zh": "桑原",     "name_en": "Kuwabara",     "portrait_id": 3},
    {"slug": "yusuke",       "slot": 3,  "rom_idx": 4,  "bank_addr": 0x00140000, "name_zh": "浦饭幽助", "name_en": "Yusuke",       "portrait_id": 4},
    {"slug": "hiei",         "slot": 4,  "rom_idx": 5,  "bank_addr": 0x00160000, "name_zh": "飞影",     "name_en": "Hiei",         "portrait_id": 5},
    {"slug": "sensui",       "slot": 5,  "rom_idx": 6,  "bank_addr": 0x00180000, "name_zh": "仙水",     "name_en": "Sensui",       "portrait_id": 6},
    {"slug": "jin",          "slot": 6,  "rom_idx": 7,  "bank_addr": 0x001A0000, "name_zh": "阵",       "name_en": "Jin",          "portrait_id": 7},
    {"slug": "itsuki",       "slot": 7,  "rom_idx": 8,  "bank_addr": 0x001C0000, "name_zh": "树",       "name_en": "Itsuki",       "portrait_id": 8},
    {"slug": "elder_toguro", "slot": 8,  "rom_idx": 9,  "bank_addr": 0x001E0000, "name_zh": "户愚吕兄", "name_en": "Elder Toguro", "portrait_id": 9},
    {"slug": "chu",          "slot": 9,  "rom_idx": 10, "bank_addr": 0x00200000, "name_zh": "酎",       "name_en": "Chu",          "portrait_id": 10},
    {"slug": "toguro",       "slot": 10, "rom_idx": 11, "bank_addr": 0x00220000, "name_zh": "户愚吕弟", "name_en": "Toguro",       "portrait_id": 11},
]

SLUG_TO_VANILLA: dict[str, dict[str, Any]] = {f["slug"]: f for f in VANILLA_FIGHTERS}
BANK_TO_VANILLA: dict[int, dict[str, Any]] = {f["bank_addr"]: f for f in VANILLA_FIGHTERS}
PORTRAIT_ID_TO_VANILLA: dict[int, dict[str, Any]] = {f["portrait_id"]: f for f in VANILLA_FIGHTERS}

STAGES_CATALOG: list[dict[str, Any]] = [
    {
        "stage_id": 0, "idx": 0, "slug": "dark_tournament",
        "name_zh": "暗黑武术会 (Stage 00)", "name_en": "Dark Tournament (Stage 00)",
        "notes_zh": "含日月昼夜循环打光（uGain）及舞台前排立柱优先级遮挡；建议 Plane B 天空远景无缝循环，Plane A 赛场地板保留透明天空区。",
        "notes_en": "Supports live day/night CRAM lighting & foreground priority cutouts; keep Plane B sky seamless and Plane A sky alpha=0.",
    },
    {
        "stage_id": 2, "idx": 1, "slug": "maze_castle",
        "name_zh": "迷宫城 (Stage 02)", "name_en": "Maze Castle (Stage 02)",
        "notes_zh": "室内石柱城堡场景，注意地面基线与石砖水平 2048px 周期对齐。",
        "notes_en": "Castle interior; align stone columns and floor seam horizontally across 2048px.",
    },
    {
        "stage_id": 4, "idx": 2, "slug": "subspace",
        "name_zh": "亚空间 (Stage 04)", "name_en": "Subspace Dimension (Stage 04)",
        "notes_zh": "高速循环卷轴维度空间，360° 水平无缝拼接非常关键，Plane A 悬浮能量链建议使用半透明发光。",
        "notes_en": "Fast continuous scrolling dimension; clean 2048px horizontal seamless wrap and translucent Plane A chains recommended.",
    },
    {
        "stage_id": 6, "idx": 3, "slug": "makai_plateau",
        "name_zh": "魔界高原 (Stage 06)", "name_en": "Makai Plateau (Stage 06)",
        "notes_zh": "开阔室外高地，远景云层/山脉与前景悬崖层次分明，适合强烈视差。",
        "notes_en": "Open demon-world plateau; strong sky/mountain vs cliff foreground parallax.",
    },
    {
        "stage_id": 8, "idx": 4, "slug": "sensui_cave",
        "name_zh": "魔界洞窟 / 仙水洞穴 (Stage 08)", "name_en": "Sensui's Cave (Stage 08)",
        "notes_zh": "洞窟暗调场景，可略微压低背景明度以突出角色轮廓与灵气泛光。",
        "notes_en": "Cavern arena; slightly darker contrast helps fighters and HDR bloom pop.",
    },
    {
        "stage_id": 10, "idx": 5, "slug": "dark_forest",
        "name_zh": "暗黑森林 (Stage 10)", "name_en": "Dark Forest (Stage 10)",
        "notes_zh": "高跳舞台（含高位树冠），顶部区域 Y=0..128 需延展树干/夜空避免高跳露白。",
        "notes_en": "High-jump arena; extend upper canopy/sky cleanly into Y=0..128.",
    },
    {
        "stage_id": 12, "idx": 6, "slug": "dimensional_ruins",
        "name_zh": "异次元遗迹 (Stage 12)", "name_en": "Dimensional Ruins (Stage 12)",
        "notes_zh": "树/里男主题遗迹，适合冷紫色调与悬浮碎石透视。",
        "notes_en": "Itsuki's dimensional ruins; cool violet palette with floating debris.",
    },
    {
        "stage_id": 14, "idx": 7, "slug": "moonlit_wilderness",
        "name_zh": "月夜荒野 (Stage 14)", "name_en": "Moonlit Wilderness (Stage 14)",
        "notes_zh": "月下草地荒野，Plane B 月夜天空 + Plane A 前景草丘与树影。",
        "notes_en": "Moonlit wilderness; Plane B moon/sky behind Plane A silhouettes & grass.",
    },
]
STAGE_ID_TO_INFO: dict[int, dict[str, Any]] = {s["stage_id"]: s for s in STAGES_CATALOG}

# In-memory volatile caches (NEVER persisted to repo!)
_VANILLA_L4_CACHE: dict[tuple[str, int], dict[str, Any]] = {}


# =============================================================================
# 1. YL42 Binary Codec (Exact layout of hd_client/src/yyh_hd.c L4AtlasHdrV2/L4PoseV2)
# =============================================================================
def parse_yl42_bytes(raw: bytes) -> dict[str, Any]:
    """Decode a `*_l4_meta.bin` (`YL42`) buffer into structured header + pose dicts."""
    if len(raw) < YL42_HDR_SIZE:
        raise ValueError(f"YL42 文件过短 ({len(raw)} bytes < {YL42_HDR_SIZE})")
    magic, char_bank, count, atlas_w, atlas_h, reserved = struct.unpack_from(YL42_HDR_FMT, raw, 0)
    if magic not in (YL42_MAGIC, YL42_SKIN_MAGIC):
        raise ValueError(f"无效的 YL42 图集魔数: {magic!r}")
    expected_sz = YL42_HDR_SIZE + count * YL42_POSE_SIZE
    if len(raw) < expected_sz:
        raise ValueError(f"YL42 文件截断: 实际 {len(raw)}B < 期望 {expected_sz}B (count={count})")
    poses: list[dict[str, Any]] = []
    off = YL42_HDR_SIZE
    for idx in range(count):
        hr, hl, rom_idx, md_w, md_h, flags, u0, v0, u1, v1, ox, oy, dw, dh = struct.unpack_from(
            YL42_POSE_FMT, raw, off
        )
        off += YL42_POSE_SIZE
        x0 = int(round(u0 * atlas_w))
        y0 = int(round(v0 * atlas_h))
        x1 = int(round(u1 * atlas_w))
        y1 = int(round(v1 * atlas_h))
        poses.append({
            "index": idx,
            "rom_idx": int(rom_idx),
            "hash_r": f"{hr:016x}",
            "hash_l": f"{hl:016x}",
            "md_w": int(md_w),
            "md_h": int(md_h),
            "flags": int(flags) | (YL42_SKIN_FLAG if magic == YL42_SKIN_MAGIC else 0),
            "u0": float(u0), "v0": float(v0), "u1": float(u1), "v1": float(v1),
            "atlas_rect": [x0, y0, max(x0 + 1, x1), max(y0 + 1, y1)],
            "off_x": round(float(ox), 4),
            "off_y": round(float(oy), 4),
            "draw_w": round(float(dw), 4),
            "draw_h": round(float(dh), 4),
        })
    return {
        "magic": magic.decode("ascii"),
        "char_bank": int(char_bank),
        "color_slot": int(reserved & 3),
        "count": int(count),
        "atlas_w": int(atlas_w),
        "atlas_h": int(atlas_h),
        "reserved": int(reserved),
        "poses": poses,
    }


def serialize_yl42_bytes(
    char_bank: int,
    poses: list[dict[str, Any]],
    atlas_w: int,
    atlas_h: int,
    *,
    color_slot: int = 0,
) -> bytes:
    """Serialize header + pose entries into exact C11 `YL42` binary metadata."""
    skin_count = sum(bool(int(p.get("flags", 1)) & YL42_SKIN_FLAG) for p in poses)
    if skin_count not in (0, len(poses)):
        raise ValueError("原版皮肤叠层与整帧替换图不能共用一个图集")
    magic = YL42_SKIN_MAGIC if skin_count else YL42_MAGIC
    buf = bytearray()
    reserved = int(color_slot) & 3
    buf.extend(struct.pack(YL42_HDR_FMT, magic, int(char_bank) & 0xFFFFFFFF, len(poses), int(atlas_w), int(atlas_h), reserved))
    for p in poses:
        hr = int(p["hash_r"], 16) if isinstance(p["hash_r"], str) else int(p["hash_r"])
        hl = int(p["hash_l"], 16) if isinstance(p["hash_l"], str) else int(p["hash_l"])
        buf.extend(
            struct.pack(
                YL42_POSE_FMT,
                hr & 0xFFFFFFFFFFFFFFFF,
                hl & 0xFFFFFFFFFFFFFFFF,
                int(p["rom_idx"]) & 0xFFFF,
                int(p["md_w"]) & 0xFFFF,
                int(p["md_h"]) & 0xFFFF,
                int(p.get("flags", 1)) & 0xFFFF,
                float(p["u0"]), float(p["v0"]), float(p["u1"]), float(p["v1"]),
                float(p["off_x"]), float(p["off_y"]),
                float(p["draw_w"]), float(p["draw_h"]),
            )
        )
    return bytes(buf)


# =============================================================================
# 2. Bit-Exact FNV-1a Hasher (matches hd_client/src/yyh_hd.c l4_fnv1a_vbuf)
# =============================================================================
def fnv1a_indexed_crop(arr: np.ndarray, *, hflip: bool = False) -> tuple[int, int, int, tuple[int, int, int, int]]:
    """Compute exact 64-bit FNV-1a hash of the tight non-zero crop of a 4bpp indexed sprite."""
    if arr is None or arr.size == 0:
        return 0, 0, 0, (0, 0, 0, 0)
    ys, xs = np.nonzero(arr != 0)
    if len(xs) == 0:
        return 0, 0, 0, (0, 0, 0, 0)
    x0, x1 = int(xs.min()), int(xs.max())
    y0, y1 = int(ys.min()), int(ys.max())
    crop = np.ascontiguousarray(arr[y0 : y1 + 1, x0 : x1 + 1], dtype=np.uint8)
    if hflip:
        crop = np.ascontiguousarray(crop[:, ::-1], dtype=np.uint8)
    bh, bw = crop.shape
    h = 0xCBF29CE484222325
    prime = 0x100000001B3
    mask = 0xFFFFFFFFFFFFFFFF
    for b in (bw & 0xFF, (bw >> 8) & 0xFF, bh & 0xFF, (bh >> 8) & 0xFF):
        h = ((h ^ b) * prime) & mask
    for b in crop.tobytes():
        h = ((h ^ b) * prime) & mask
    return h, int(bw), int(bh), (x0, y0, x1 + 1, y1 + 1)


def compute_pose_hashes(arr: np.ndarray) -> dict[str, Any]:
    hr, bw, bh, bbox = fnv1a_indexed_crop(arr, hflip=False)
    hl, _, _, _ = fnv1a_indexed_crop(arr, hflip=True)
    return {
        "hash_r": f"{hr:016x}",
        "hash_l": f"{hl:016x}",
        "md_w": bw,
        "md_h": bh,
        "bbox": list(bbox),
    }


# =============================================================================
# 3. Unclipped Vanilla Fighter ROM Decoder (In-RAM Only — Zero Disk Copyrights!)
# =============================================================================
def decode_meta_sprite_unclipped(
    rom_bytes: bytes,
    bank_addr: int,
    meta_addr: int,
    meta_end: int,
    slot_idx: int,
) -> np.ndarray | None:
    """Decode a Treasure 1994 meta-sprite onto a 320x320 unclipped canvas (no 112px crop!)."""
    if meta_addr + 2 > len(rom_bytes):
        return None
    first_off = struct.unpack_from(">H", rom_bytes, meta_addr)[0]
    n_slots = first_off // 2
    if slot_idx < 0 or slot_idx >= n_slots:
        return None
    off = struct.unpack_from(">H", rom_bytes, meta_addr + slot_idx * 2)[0]
    if off < first_off or meta_addr + off + 4 > meta_end:
        return None
    p = meta_addr + off
    vram: dict[int, bytes] = {}
    for _ in range(8):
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

    CW, CH = 320, 320
    canvas = np.zeros((CH, CW), dtype=np.uint8)
    for _ in range(48):
        if p + 4 > meta_end:
            break
        b0, b1, b2, b3 = rom_bytes[p : p + 4]
        p += 4
        is_last = (b0 & 0x80) != 0
        if b0 == 0x80 and b1 == 0 and b2 == 0 and b3 == 0:
            break
        cx_rel = (b0 & 0x7F) - 0x40
        tw = ((b2 >> 2) & 3) + 1
        th = (b2 & 3) + 1
        hflip = (b2 & 0x10) != 0
        vflip = (b2 & 0x20) != 0
        x0 = 160 + cx_rel - tw * 4
        y0 = 160 + b1 - th * 4
        blk = np.zeros((th * 8, tw * 8), dtype=np.uint8)
        for tx in range(tw):
            for ty in range(th):
                td = vram.get((b3 + tx * th + ty) & 0xFF)
                if td is None:
                    continue
                for r in range(8):
                    ro = ty * 8 + r
                    cb = tx * 8
                    bo = r * 4
                    for c in range(4):
                        byte = td[bo + c]
                        blk[ro, cb + c * 2] = (byte >> 4) & 0xF
                        blk[ro, cb + c * 2 + 1] = byte & 0xF
        if hflip:
            blk = blk[:, ::-1]
        if vflip:
            blk = blk[::-1, :]
        sy0 = max(0, -y0)
        sy1 = min(th * 8, CH - y0)
        sx0 = max(0, -x0)
        sx1 = min(tw * 8, CW - x0)
        if sy0 < sy1 and sx0 < sx1:
            sub = blk[sy0:sy1, sx0:sx1]
            dst = canvas[y0 + sy0 : y0 + sy1, x0 + sx0 : x0 + sx1]
            m = (sub != 0) & (dst == 0)
            dst[m] = sub[m]
        if is_last:
            break
    return canvas


def _build_rom_idx_anim_tags(animations: dict[str, list[dict[str, Any]]]) -> tuple[dict[int, list[str]], list[dict[str, Any]]]:
    """Map each meta-sprite `rom_idx` to its human-readable animation names & build animation catalog."""
    tags_by_ridx: dict[int, list[str]] = collections.defaultdict(list)
    anim_list: list[dict[str, Any]] = []
    for aid_s, kfs in sorted(animations.items(), key=lambda kv: int(kv[0])):
        aid = int(aid_s)
        if not kfs:
            continue
        meta = ANIM_META_BY_ID.get(aid)
        if meta:
            aname = meta["name"]
            acat = meta.get("cat", "other")
            ainput = meta.get("input", "")
        elif aid >= 160:
            aname = f"必杀/特殊 #{aid}"
            acat = "special"
            ainput = ""
        else:
            aname = f"动作 #{aid}"
            acat = "other"
            ainput = ""
        seq = []
        for kf in kfs:
            ridx = int(kf.get("hb_slot", kf.get("meta_slot", kf.get("slot", 0))))
            dur = max(1, int(kf.get("dur", 4)))
            seq.append({"rom_idx": ridx, "dur": dur, "dx": int(kf.get("dx", 0)), "dy": int(kf.get("dy", 0))})
            if aname not in tags_by_ridx[ridx]:
                tags_by_ridx[ridx].append(aname)
        anim_list.append({
            "id": aid,
            "name": aname,
            "cat": acat,
            "input": ainput,
            "frames": seq,
        })
    return dict(tags_by_ridx), anim_list


def get_vanilla_l4_reference_bundle(slug_or_slot: str | int, base_rom_path: str | None = None) -> dict[str, Any]:
    """Decode & cache (in RAM only!) all poses, hashes, animations & portrait for one of the 11 vanilla fighters."""
    if isinstance(slug_or_slot, str):
        vinfo = SLUG_TO_VANILLA.get(slug_or_slot.lower())
        if vinfo is None:
            raise ValueError(f"未知原版角色: {slug_or_slot}")
        slot = int(vinfo["slot"])
    else:
        slot = int(slug_or_slot)
        vinfo = VANILLA_FIGHTERS[slot]

    rom_info = verify_official_rom(base_rom_path)
    crc = rom_info["crc32"]
    ckey = (crc, slot)
    if ckey in _VANILLA_L4_CACHE:
        return _VANILLA_L4_CACHE[ckey]

    rom: bytes = rom_info["bytes"]
    sinfo = ROM_FIGHTER_SLOTS[slot]

    # 1. Palettes (4P)
    pal_a = sinfo["pal_addr"]
    palettes = {
        "p1": snap_palette(decode_cram_palette(rom[pal_a : pal_a + 32])),
        "p2": snap_palette(decode_cram_palette(rom[pal_a + 32 : pal_a + 64])),
        "p3": snap_palette(decode_cram_palette(rom[pal_a + 64 : pal_a + 96])),
        "p4": snap_palette(decode_cram_palette(rom[pal_a + 96 : pal_a + 128])),
    }

    # 2. Portrait 32x32 indexed -> RGBA
    p_addr = sinfo["portrait_addr"]
    port_idx = decode_col_major_4bpp(rom[p_addr : p_addr + 512], 4, 4)
    port_rgba = np.array(indexed_to_rgba(port_idx, palettes["p1"]), dtype=np.uint8)

    # 3. Animation table
    parsed_anim = parse_animation_table(rom, base=sinfo["orig_anim"], end=sinfo["orig_hbox"])
    tags_by_ridx, anim_list = _build_rom_idx_anim_tags(parsed_anim.get("anims", {}))

    # 4. Decode all valid unique meta-sprite slots (unclipped!)
    ma, me = sinfo["orig_meta"], sinfo["orig_anim"]
    first_off = struct.unpack_from(">H", rom, ma)[0]
    n_slots = first_off // 2

    poses_by_ridx: dict[int, dict[str, Any]] = {}
    crops_by_ridx: dict[int, np.ndarray] = {}
    seen_hashes: set[int] = set()
    pose_order: list[int] = []

    for ridx in range(n_slots):
        arr = decode_meta_sprite_unclipped(rom, sinfo["bank_addr"], ma, me, ridx)
        if arr is None:
            continue
        hr, bw, bh, bbox = fnv1a_indexed_crop(arr, hflip=False)
        if bw < 6 or bh < 6:
            continue
        hl, _, _, _ = fnv1a_indexed_crop(arr, hflip=True)
        crop = np.ascontiguousarray(arr[bbox[1] : bbox[3], bbox[0] : bbox[2]], dtype=np.uint8)
        crops_by_ridx[ridx] = crop
        tags = tags_by_ridx.get(ridx, [])
        label = tags[0] if tags else f"Pose #{ridx:03d}"
        is_dup = hr in seen_hashes
        seen_hashes.add(hr)
        poses_by_ridx[ridx] = {
            "pose_id": f"pose_{ridx:03d}",
            "rom_idx": ridx,
            "rom_indices": [ridx],
            "hash_r": f"{hr:016x}",
            "hash_l": f"{hl:016x}",
            "md_w": bw,
            "md_h": bh,
            "flags": 1,
            "off_x": 0.0,
            "off_y": 0.0,
            "draw_w": float(bw),
            "draw_h": float(bh),
            "label": label,
            "anim_tags": tags[:4],
            "is_duplicate_hash": is_dup,
        }
        pose_order.append(ridx)

    bundle = {
        "kind": "vanilla",
        "slug": vinfo["slug"],
        "slot": slot,
        "rom_idx": vinfo["rom_idx"],
        "bank_addr": vinfo["bank_addr"],
        "name_zh": vinfo["name_zh"],
        "name_en": vinfo["name_en"],
        "palettes": palettes,
        "portrait_rgba": port_rgba,
        "poses_by_ridx": poses_by_ridx,
        "crops_by_ridx": crops_by_ridx,
        "pose_order": pose_order,
        "animations": anim_list,
    }
    _VANILLA_L4_CACHE[ckey] = bundle
    return bundle


# =============================================================================
# 4. Custom `.yyhchar` / Character Studio Fighter Discovery & Exact VDP Decoder
# =============================================================================
def discover_custom_fighters() -> list[dict[str, Any]]:
    """Discover all available custom fighters from BOTH `char_mods/*.yyhchar` and `character_studio/projects/`."""
    found: dict[str, dict[str, Any]] = {}

    # 1. Installed Launcher `.yyhchar` mods
    if CHAR_MODS_DIR.is_dir():
        for zp in sorted(CHAR_MODS_DIR.glob("*.yyhchar"), key=lambda p: p.name.lower()):
            if not zp.is_file():
                continue
            try:
                with zipfile.ZipFile(zp, "r") as zf:
                    if "character.json" not in zf.namelist():
                        continue
                    data = json.loads(zf.read("character.json").decode("utf-8"))
                    prof = data.get("profile", {})
                    mid = zp.stem
                    found[mid] = {
                        "mod_id": mid,
                        "name": str(prof.get("name") or mid),
                        "kanji": str(prof.get("kanji") or ""),
                        "author": str(prof.get("author") or "Community"),
                        "version": str(prof.get("version") or "1.0"),
                        "project_kind": str(data.get("project_kind") or "original"),
                        "vanilla_slot": data.get("vanilla_slot"),
                        "source": "char_mod",
                        "path": str(zp.resolve()),
                        "has_studio_project": False,
                    }
            except Exception:
                continue

    # 2. Character Studio projects (`character_studio/projects/<pid>/project.json`)
    if CHAR_STUDIO_PROJECTS_DIR.is_dir():
        for pd in sorted(CHAR_STUDIO_PROJECTS_DIR.iterdir(), key=lambda p: p.name.lower()):
            pj = pd / "project.json"
            if not pj.is_file():
                continue
            try:
                data = json.loads(pj.read_text(encoding="utf-8"))
                prof = data.get("profile", {})
                mid = pd.name
                if mid in found:
                    found[mid]["has_studio_project"] = True
                    found[mid]["studio_path"] = str(pd.resolve())
                else:
                    found[mid] = {
                        "mod_id": mid,
                        "name": str(prof.get("name") or mid),
                        "kanji": str(prof.get("kanji") or ""),
                        "author": str(prof.get("author") or "Community"),
                        "version": str(prof.get("version") or "1.0"),
                        "project_kind": str(data.get("project_kind") or "original"),
                        "vanilla_slot": data.get("vanilla_slot"),
                        "source": "studio_project",
                        "path": str(pd.resolve()),
                        "has_studio_project": True,
                        "studio_path": str(pd.resolve()),
                    }
            except Exception:
                continue

    return sorted(found.values(), key=lambda d: d["mod_id"].lower())


def _roundtrip_vdp_packed_frame(arr: np.ndarray) -> np.ndarray:
    """Pack a 112x112 studio frame through `pack_frame_to_treasure_vdp` and decode back to exact MD VDP SAT pixels
    so FNV-1a hashes match `yyh_hd.dll`'s real-time VRAM rasterizer 100.00% bit-for-bit!"""
    if arr is None or arr.size == 0:
        return np.zeros((CANVAS_H, CANVAS_W), dtype=np.uint8)
    ys, xs = np.nonzero(arr != 0)
    if len(xs) == 0:
        return np.zeros((CANVAS_H, CANVAS_W), dtype=np.uint8)
    t_bytes, d_bytes, n_tiles = pack_frame_to_treasure_vdp(arr, 0, y_offset_rom=2)
    if n_tiles <= 0 or len(d_bytes) < 8:
        return arr
    # Parse back exact DMA + piece list from d_bytes + t_bytes
    p = 0
    vram: dict[int, bytes] = {}
    for _ in range(8):
        if p + 4 > len(d_bytes):
            break
        w0, b_voff, b_cnt = struct.unpack_from(">HBB", d_bytes, p)
        p += 4
        start_tile = w0 & 0x7FFF
        for ti in range(b_cnt):
            to = (start_tile + ti) * 32
            if to + 32 <= len(t_bytes):
                vram[(b_voff + ti) & 0xFF] = t_bytes[to : to + 32]
        if w0 & 0x8000:
            break
    CW, CH = 256, 256
    canvas = np.zeros((CH, CW), dtype=np.uint8)
    for _ in range(48):
        if p + 4 > len(d_bytes):
            break
        b0, b1, b2, b3 = d_bytes[p : p + 4]
        p += 4
        is_last = (b0 & 0x80) != 0
        if b0 == 0x80 and b1 == 0 and b2 == 0 and b3 == 0:
            break
        cx_rel = (b0 & 0x7F) - 0x40
        tw = ((b2 >> 2) & 3) + 1
        th = (b2 & 3) + 1
        hflip = (b2 & 0x10) != 0
        vflip = (b2 & 0x20) != 0
        x0 = 128 + cx_rel - tw * 4
        y0 = 128 + b1 - th * 4
        blk = np.zeros((th * 8, tw * 8), dtype=np.uint8)
        for tx in range(tw):
            for ty in range(th):
                td = vram.get((b3 + tx * th + ty) & 0xFF)
                if td is None:
                    continue
                for r in range(8):
                    ro = ty * 8 + r
                    cb = tx * 8
                    bo = r * 4
                    for c in range(4):
                        byte = td[bo + c]
                        blk[ro, cb + c * 2] = (byte >> 4) & 0xF
                        blk[ro, cb + c * 2 + 1] = byte & 0xF
        if hflip:
            blk = blk[:, ::-1]
        if vflip:
            blk = blk[::-1, :]
        sy0 = max(0, -y0)
        sy1 = min(th * 8, CH - y0)
        sx0 = max(0, -x0)
        sx1 = min(tw * 8, CW - x0)
        if sy0 < sy1 and sx0 < sx1:
            sub = blk[sy0:sy1, sx0:sx1]
            dst = canvas[y0 + sy0 : y0 + sy1, x0 + sx0 : x0 + sx1]
            m = (sub != 0) & (dst == 0)
            dst[m] = sub[m]
        if is_last:
            break
    return canvas


def decode_custom_fighter_bundle(
    mod_id: str,
    *,
    source_path: str | Path | None = None,
    base_rom_path: str | None = None,
) -> dict[str, Any]:
    """Decode any custom `.yyhchar` OR `character_studio/projects/<mod_id>` into L4 HD reference poses.

    Returns exact VDP-packed FNV-1a hashes, `rom_indices` per unique frame name, 1x pixel references,
    32x32 portrait RGBA, palettes, and playable animation sequences!
    """
    src: Path | None = Path(source_path) if source_path else None
    if src is None:
        cand_mod = CHAR_MODS_DIR / f"{mod_id}.yyhchar"
        cand_proj = CHAR_STUDIO_PROJECTS_DIR / mod_id
        if cand_mod.is_file():
            src = cand_mod
        elif (cand_proj / "project.json").is_file():
            src = cand_proj
        else:
            raise FileNotFoundError(f"找不到自定义角色 '{mod_id}'（未在 char_mods/ 或 character_studio/projects/ 中找到）")

    frames_idx: dict[str, np.ndarray] = {}
    portrait_idx: np.ndarray | None = None

    if src.is_file():
        with zipfile.ZipFile(src, "r") as zf:
            data = json.loads(zf.read("character.json").decode("utf-8"))
            pals_raw = data.get("palettes", {})
            p1 = snap_palette(pals_raw.get("p1", DEFAULT_P1_PALETTE))
            for name in zf.namelist():
                if name.startswith("frames/") and name.endswith(".png"):
                    stem = Path(name).stem
                    img = Image.open(io.BytesIO(zf.read(name)))
                    if img.mode == "P":
                        frames_idx[stem] = np.array(img, dtype=np.uint8)
                    else:
                        rgba = np.array(img.convert("RGBA"), dtype=np.uint8)
                        frames_idx[stem] = _rgba_to_nearest_idx(rgba, p1)
                elif name == "portrait.png":
                    pimg = Image.open(io.BytesIO(zf.read(name)))
                    if pimg.mode == "P":
                        portrait_idx = np.array(pimg, dtype=np.uint8)
                    else:
                        portrait_idx = _rgba_to_nearest_idx(np.array(pimg.convert("RGBA"), dtype=np.uint8), p1)
    else:
        data = load_project_json(src.name)
        pals_raw = data.get("palettes", {})
        p1 = snap_palette(pals_raw.get("p1", DEFAULT_P1_PALETTE))
        fdir = src / "frames"
        if fdir.is_dir():
            for npy in sorted(fdir.glob("*.npy")):
                frames_idx[npy.stem] = load_frame_npy(src.name, npy.stem)
        p_npy = src / "portrait.npy"
        if p_npy.is_file():
            portrait_idx = np.load(p_npy).astype(np.uint8)

    pals_raw = data.get("palettes", {})
    p1 = snap_palette(pals_raw.get("p1", DEFAULT_P1_PALETTE))
    palettes = {
        k: snap_palette(pals_raw.get(k, p1))
        for k in ("p1", "p2", "p3", "p4")
    }
    prof = data.get("profile", {})
    project_kind = str(data.get("project_kind") or "original")
    vanilla_slot = data.get("vanilla_slot")

    # If vanilla_mod, inherit un-overridden frames & portrait live from user's verified ROM!
    van_bundle = None
    if project_kind == "vanilla_mod" and vanilla_slot is not None:
        try:
            van_bundle = get_vanilla_l4_reference_bundle(int(vanilla_slot), base_rom_path=base_rom_path)
            if portrait_idx is None:
                # Re-use vanilla portrait RGBA directly
                pass
        except Exception:
            van_bundle = None

    if portrait_idx is not None:
        port_rgba = np.array(indexed_to_rgba(portrait_idx, palettes["p1"]), dtype=np.uint8)
    elif van_bundle is not None:
        port_rgba = van_bundle["portrait_rgba"].copy()
    else:
        port_rgba = np.zeros((32, 32, 4), dtype=np.uint8)

    # Map slot_to_frame -> unique pose_id -> list of rom_idx
    slot_to_frame: dict[str, str] = data.get("slot_to_frame", {})
    rindices_by_fname: dict[str, list[int]] = collections.defaultdict(list)
    for sl_s, fn in sorted(slot_to_frame.items(), key=lambda kv: int(kv[0])):
        if fn:
            rindices_by_fname[str(fn)].append(int(sl_s))

    # Build animation sequences mapped to both rom_idx and pose_id
    raw_anims = data.get("animations", {})
    tags_by_fname: dict[str, list[str]] = collections.defaultdict(list)
    anim_list: list[dict[str, Any]] = []
    for aid_s, kfs in sorted(raw_anims.items(), key=lambda kv: int(kv[0])):
        aid = int(aid_s)
        if not kfs:
            continue
        meta = ANIM_META_BY_ID.get(aid)
        aname = meta["name"] if meta else (f"必杀/特殊 #{aid}" if aid >= 160 else f"动作 #{aid}")
        acat = meta.get("cat", "other") if meta else ("special" if aid >= 160 else "other")
        ainput = meta.get("input", "") if meta else ""
        seq = []
        for kf in kfs:
            ridx = int(kf.get("hb_slot", kf.get("meta_slot", kf.get("slot", 0))))
            dur = max(1, int(kf.get("dur", 4)))
            fn = slot_to_frame.get(str(ridx), "")
            if not fn and van_bundle is not None and ridx in van_bundle["poses_by_ridx"]:
                fn = f"pose_{ridx:03d}"
            seq.append({"rom_idx": ridx, "pose_id": fn, "dur": dur, "dx": int(kf.get("dx", 0)), "dy": int(kf.get("dy", 0))})
            if fn and aname not in tags_by_fname[fn]:
                tags_by_fname[fn].append(aname)
        anim_list.append({"id": aid, "name": aname, "cat": acat, "input": ainput, "frames": seq})

    poses: list[dict[str, Any]] = []
    crops_by_pose_id: dict[str, np.ndarray] = {}

    if project_kind == "vanilla_mod" and van_bundle is not None:
        # Include all vanilla poses + any custom overrides
        for ridx in van_bundle["pose_order"]:
            vp = dict(van_bundle["poses_by_ridx"][ridx])
            pid = vp["pose_id"]
            # Check if overridden by custom frame
            fn = slot_to_frame.get(str(ridx), "")
            if fn and fn in frames_idx and not is_vanilla_frame_name(fn):
                vdp_arr = _roundtrip_vdp_packed_frame(frames_idx[fn])
                hr, bw, bh, bbox = fnv1a_indexed_crop(vdp_arr, hflip=False)
                if bw >= 4 and bh >= 4:
                    hl, _, _, _ = fnv1a_indexed_crop(vdp_arr, hflip=True)
                    crops_by_pose_id[pid] = np.ascontiguousarray(vdp_arr[bbox[1]:bbox[3], bbox[0]:bbox[2]], dtype=np.uint8)
                    vp.update({
                        "hash_r": f"{hr:016x}", "hash_l": f"{hl:016x}",
                        "md_w": bw, "md_h": bh, "draw_w": float(bw), "draw_h": float(bh),
                    })
                else:
                    crops_by_pose_id[pid] = van_bundle["crops_by_ridx"][ridx]
            else:
                crops_by_pose_id[pid] = van_bundle["crops_by_ridx"][ridx]
            poses.append(vp)
    else:
        # Original custom character: one editable HD pose per UNIQUE frame name!
        # Order frames by first bound rom_idx (then alphabetically) so idle/walk come first!
        ordered_fnames = sorted(
            set(rindices_by_fname.keys()) | set(frames_idx.keys()),
            key=lambda fn: (min(rindices_by_fname.get(fn, [9999])), fn),
        )
        for fn in ordered_fnames:
            arr = frames_idx.get(fn)
            if arr is None:
                continue
            vdp_arr = _roundtrip_vdp_packed_frame(arr)
            hr, bw, bh, bbox = fnv1a_indexed_crop(vdp_arr, hflip=False)
            if bw < 4 or bh < 4:
                continue
            hl, _, _, _ = fnv1a_indexed_crop(vdp_arr, hflip=True)
            crop = np.ascontiguousarray(vdp_arr[bbox[1] : bbox[3], bbox[0] : bbox[2]], dtype=np.uint8)
            rlist = sorted(set(rindices_by_fname.get(fn, [])))
            if not rlist:
                continue  # Unbound draft frame not used in any slot
            crops_by_pose_id[fn] = crop
            tags = tags_by_fname.get(fn, [])
            poses.append({
                "pose_id": fn,
                "rom_idx": rlist[0],
                "rom_indices": rlist,
                "hash_r": f"{hr:016x}",
                "hash_l": f"{hl:016x}",
                "md_w": bw,
                "md_h": bh,
                "flags": 1,
                "off_x": 0.0,
                "off_y": 0.0,
                "draw_w": float(bw),
                "draw_h": float(bh),
                "label": f"{fn}" + (f" · {tags[0]}" if tags else ""),
                "anim_tags": tags[:4],
                "is_duplicate_hash": False,
            })

    return {
        "kind": "custom",
        "mod_id": mod_id,
        "name": str(prof.get("name") or mod_id),
        "kanji": str(prof.get("kanji") or ""),
        "project_kind": project_kind,
        "vanilla_slot": vanilla_slot,
        "source_path": str(src.resolve()),
        "palettes": palettes,
        "portrait_rgba": port_rgba,
        "poses": poses,
        "crops_by_pose_id": crops_by_pose_id,
        "animations": anim_list,
    }


def _rgba_to_nearest_idx(rgba: np.ndarray, palette_16: list[list[int]]) -> np.ndarray:
    """Quantize an RGBA sprite back to 0..15 indices against its 16-color MD palette."""
    h, w, _ = rgba.shape
    out = np.zeros((h, w), dtype=np.uint8)
    alpha = rgba[:, :, 3]
    fg = alpha >= 128
    if not fg.any():
        return out
    pal = np.array(palette_16[1:16], dtype=np.int32)  # (15, 3)
    rgb = rgba[fg, :3].astype(np.int32)               # (N, 3)
    diff = rgb[:, None, :] - pal[None, :, :]          # (N, 15, 3)
    dist = (diff * diff).sum(axis=2)
    out[fg] = (np.argmin(dist, axis=1) + 1).astype(np.uint8)
    return out


# =============================================================================
# 5. Pure PIL + NumPy Image Processing & Calibration Toolkit
# =============================================================================
def strip_chroma_background(
    img: Image.Image,
    *,
    mode: str = "white",
    thresh: int = 232,
    soft: int = 28,
    remove_interior: bool = False,
) -> Image.Image:
    """Clean white / green-screen background removal with edge flood-fill & anti-alias de-fringing."""
    rgba = np.array(img.convert("RGBA"), dtype=np.uint8)
    rgb = rgba[:, :, :3].astype(np.int16)
    h, w, _ = rgb.shape

    if mode == "auto":
        # Inspect 4 corners: if strongly green -> green, if bright neutral -> white, else no-op
        corners = np.array([rgb[0, 0], rgb[0, w - 1], rgb[h - 1, 0], rgb[h - 1, w - 1]])
        mean_c = corners.mean(axis=0)
        if mean_c[1] > 140 and mean_c[1] - max(mean_c[0], mean_c[2]) > 45:
            mode = "green"
        elif mean_c.min() > 215 and (mean_c.max() - mean_c.min()) < 30:
            mode = "white"
        else:
            return img.convert("RGBA")

    if mode == "green":
        r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
        g_dom = g - np.maximum(r, b)
        near_bg = (g >= 90) & (g_dom >= 28)
        strict_bg = (g >= 115) & (g_dom >= 55)
        score = g_dom
        s_lo, s_hi = 28.0, 55.0
    else:
        mn = rgb.min(axis=2)
        mx = rgb.max(axis=2)
        sat = mx - mn
        near_bg = (mn >= thresh - soft) & (sat <= 34)
        strict_bg = (mn >= thresh) & (sat <= 22)
        score = mn
        s_lo, s_hi = float(thresh - soft), float(thresh)

    if remove_interior:
        vis = near_bg.copy()
    else:
        vis = np.zeros((h, w), dtype=bool)
        q: collections.deque[tuple[int, int]] = collections.deque()
        for x in range(w):
            for y in (0, h - 1):
                if near_bg[y, x] and not vis[y, x]:
                    vis[y, x] = True
                    q.append((y, x))
        for y in range(h):
            for x in (0, w - 1):
                if near_bg[y, x] and not vis[y, x]:
                    vis[y, x] = True
                    q.append((y, x))
        while q:
            cy, cx = q.popleft()
            if cy > 0 and not vis[cy - 1, cx] and near_bg[cy - 1, cx]:
                vis[cy - 1, cx] = True; q.append((cy - 1, cx))
            if cy + 1 < h and not vis[cy + 1, cx] and near_bg[cy + 1, cx]:
                vis[cy + 1, cx] = True; q.append((cy + 1, cx))
            if cx > 0 and not vis[cy, cx - 1] and near_bg[cy, cx - 1]:
                vis[cy, cx - 1] = True; q.append((cy, cx - 1))
            if cx + 1 < w and not vis[cy, cx + 1] and near_bg[cy, cx + 1]:
                vis[cy, cx + 1] = True; q.append((cy, cx + 1))

    alpha = rgba[:, :, 3].copy()
    alpha[vis & strict_bg] = 0
    soft_m = vis & (~strict_bg)
    if soft_m.any():
        frac = np.clip((s_hi - score[soft_m].astype(np.float32)) / max(1.0, s_hi - s_lo), 0.0, 1.0)
        alpha[soft_m] = np.minimum(alpha[soft_m], (frac * 255.0).astype(np.uint8))

    if mode == "green":
        # Suppress green spill on remaining foreground edge pixels
        bg = alpha < 20
        dil = _dilate_bool_4(bg)
        spill = dil & (~bg) & (rgb[:, :, 1] > np.maximum(rgb[:, :, 0], rgb[:, :, 2]))
        if spill.any():
            rgba[spill, 1] = np.maximum(rgba[spill, 0], rgba[spill, 2])
    rgba[:, :, 3] = alpha
    out = Image.fromarray(rgba, "RGBA")
    return defringe_alpha_halo(out, strength=0.65)


def strip_background_ref_guided(
    img: Image.Image,
    ref_img: Image.Image | None = None,
    *,
    mode: str = "auto",
    thresh: int = 232,
    soft: int = 28,
    edge_inset: int = 0,
    interior_overlap: float = 0.72,
    defringe_strength: float = 0.72,
) -> Image.Image:
    """Reference-guided white-clothing-safe background keyer + residual grid-border stripper.

    1. Optional `edge_inset` (e.g. 6-7px for 4x4 sprite sheets) trims faint cell divider borders cleanly.
    2. Auto-detects transparent RGBA, green-screen, or white studio background from corners.
    3. Runs exterior flood-fill (preserving white T-shirts, white caps, white stars/shoes 100% opaque).
    4. When `ref_img` is provided on a white background, inspects enclosed strictly-pure-white interior
       pockets (`min>=242, sat<=14`) and removes ONLY pockets whose overlap with transparent pixels in
       the aligned reference sprite is >= `interior_overlap` (e.g. enclosed arm-loop gaps!).
    5. Runs edge halo de-fringing for spotless 0.0% white fringe.
    """
    rgba_im = img.convert("RGBA")
    if edge_inset > 0 and rgba_im.width > edge_inset * 2 + 12 and rgba_im.height > edge_inset * 2 + 12:
        rgba_im = rgba_im.crop((edge_inset, edge_inset, rgba_im.width - edge_inset, rgba_im.height - edge_inset))

    arr_in = np.array(rgba_im, dtype=np.uint8)
    h, w, _ = arr_in.shape
    eff_mode = mode
    if eff_mode == "auto":
        corners_a = [arr_in[0, 0, 3], arr_in[0, w - 1, 3], arr_in[h - 1, 0, 3], arr_in[h - 1, w - 1, 3]]
        if sum(1 for a in corners_a if a < 30) >= 3:
            # Already transparent RGBA: just optional light defringe
            return defringe_alpha_halo(rgba_im, strength=defringe_strength) if defringe_strength > 0 else rgba_im
        corners_rgb = np.array([arr_in[0, 0, :3], arr_in[0, w - 1, :3], arr_in[h - 1, 0, :3], arr_in[h - 1, w - 1, :3]], dtype=np.int16)
        mean_c = corners_rgb.mean(axis=0)
        if mean_c[1] > 140 and mean_c[1] - max(mean_c[0], mean_c[2]) > 45:
            eff_mode = "green"
        elif mean_c.min() > 210 and (mean_c.max() - mean_c.min()) < 34:
            eff_mode = "white"
        else:
            return defringe_alpha_halo(rgba_im, strength=defringe_strength) if defringe_strength > 0 else rgba_im

    # Exterior flood-fill (keeps all interior white clothing 100% solid!)
    keyed = strip_chroma_background(rgba_im, mode=eff_mode, thresh=thresh, soft=soft, remove_interior=False)

    # Reference-guided interior pocket removal for enclosed white gaps (e.g. arms-on-hips triangle)
    if eff_mode == "white" and ref_img is not None:
        arr = np.array(keyed, dtype=np.uint8)
        alpha = arr[:, :, 3]
        ys, xs = np.nonzero(alpha >= 16)
        if len(xs) >= 16:
            x0, x1 = int(xs.min()), int(xs.max()) + 1
            y0, y1 = int(ys.min()), int(ys.max()) + 1
            bw, bh = x1 - x0, y1 - y0
            if bw >= 12 and bh >= 12:
                ref_trim = trim_transparent_bbox(ref_img.convert("RGBA"))
                if ref_trim.width >= 4 and ref_trim.height >= 4:
                    ref_scaled = ref_trim.resize((bw, bh), Image.Resampling.NEAREST)
                    ref_alpha = np.array(ref_scaled, dtype=np.uint8)[:, :, 3]
                    ref_bg = ref_alpha < 32

                    sub = arr[y0:y1, x0:x1]
                    rgb = sub[:, :, :3].astype(np.int16)
                    mn = rgb.min(axis=2)
                    sat = rgb.max(axis=2) - mn
                    cand = (sub[:, :, 3] > 200) & (mn >= 242) & (sat <= 14)

                    if cand.any():
                        visited = np.zeros((bh, bw), dtype=bool)
                        cy_arr, cx_arr = np.nonzero(cand)
                        removed_any = False
                        for sy, sx in zip(cy_arr.tolist(), cx_arr.tolist()):
                            if visited[sy, sx]:
                                continue
                            # BFS connected component of strictly-pure-white interior region
                            q: collections.deque[tuple[int, int]] = collections.deque([(sy, sx)])
                            visited[sy, sx] = True
                            comp: list[tuple[int, int]] = []
                            touches_border = False
                            while q:
                                py, px = q.popleft()
                                comp.append((py, px))
                                if py == 0 or py == bh - 1 or px == 0 or px == bw - 1:
                                    touches_border = True
                                if py > 0 and cand[py - 1, px] and not visited[py - 1, px]:
                                    visited[py - 1, px] = True; q.append((py - 1, px))
                                if py + 1 < bh and cand[py + 1, px] and not visited[py + 1, px]:
                                    visited[py + 1, px] = True; q.append((py + 1, px))
                                if px > 0 and cand[py, px - 1] and not visited[py, px - 1]:
                                    visited[py, px - 1] = True; q.append((py, px - 1))
                                if px + 1 < bw and cand[py, px + 1] and not visited[py, px + 1]:
                                    visited[py, px + 1] = True; q.append((py, px + 1))
                            # Ignore tiny highlights (<12px) or huge regions (>30% of sprite)
                            if touches_border or len(comp) < 12 or len(comp) > int(bw * bh * 0.30):
                                continue
                            bg_hits = sum(1 for py, px in comp if ref_bg[py, px])
                            if bg_hits / float(len(comp)) >= float(interior_overlap):
                                for py, px in comp:
                                    sub[py, px, 3] = 0
                                removed_any = True
                        if removed_any:
                            arr[y0:y1, x0:x1] = sub
                            keyed = Image.fromarray(arr, "RGBA")

    if defringe_strength > 0:
        keyed = defringe_alpha_halo(keyed, strength=defringe_strength)
    return keyed


ALT_SKIN_PRESETS: dict[str, dict[str, Any]] = {
    "kof_blue": {
        "name_zh": "2P 经典苍蓝战衣",
        "name_en": "Classic Cobalt 2P",
        "hue_shift": 215.0,
        "sat_scale": 1.05,
        "val_scale": 0.96,
        "protect_skin": True,
        "protect_hair_gold": True,
    },
    "shadow_purple": {
        "name_zh": "暗影紫罗兰",
        "name_en": "Shadow Amethyst",
        "hue_shift": 275.0,
        "sat_scale": 1.08,
        "val_scale": 0.90,
        "protect_skin": True,
        "protect_hair_gold": False,
    },
    "emerald_jade": {
        "name_zh": "翠玉疾风绿",
        "name_en": "Emerald Gale",
        "hue_shift": 135.0,
        "sat_scale": 1.02,
        "val_scale": 0.95,
        "protect_skin": True,
        "protect_hair_gold": True,
    },
    "crimson_gold": {
        "name_zh": "赤红战神",
        "name_en": "Crimson Warlord",
        "hue_shift": 150.0,
        "sat_scale": 1.12,
        "val_scale": 0.96,
        "protect_skin": True,
        "protect_hair_gold": False,
    },
    "midnight_noir": {
        "name_zh": "午夜黑曜",
        "name_en": "Midnight Noir",
        "hue_shift": 0.0,
        "sat_scale": 0.22,
        "val_scale": 0.62,
        "protect_skin": True,
        "protect_hair_gold": True,
    },
    "golden_aura": {
        "name_zh": "黄金斗气",
        "name_en": "Golden Aura",
        "hue_shift": 42.0,
        "sat_scale": 1.15,
        "val_scale": 1.04,
        "protect_skin": True,
        "protect_hair_gold": False,
    },
    "custom_hue": {
        "name_zh": "自定义色相偏移",
        "name_en": "Custom Hue Shift",
        "hue_shift": 180.0,
        "sat_scale": 1.0,
        "val_scale": 1.0,
        "protect_skin": True,
        "protect_hair_gold": False,
    },
}


def recolor_alt_skin_image(
    img: Image.Image,
    *,
    preset: str = "kof_blue",
    hue_shift: float | None = None,
    sat_scale: float | None = None,
    val_scale: float | None = None,
    protect_skin: bool | None = None,
    protect_hair_gold: bool | None = None,
) -> Image.Image:
    """Derive a crisp 2P/3P/4P alt-color skin from a P1 HD sprite while protecting ink, whites, skin & optional blonde hair."""
    spec = ALT_SKIN_PRESETS.get(preset, ALT_SKIN_PRESETS["custom_hue"])
    eff_hue = float(spec["hue_shift"] if hue_shift is None else hue_shift)
    eff_sat = float(spec["sat_scale"] if sat_scale is None else sat_scale)
    eff_val = float(spec["val_scale"] if val_scale is None else val_scale)
    eff_skin = bool(spec["protect_skin"] if protect_skin is None else protect_skin)
    eff_gold = bool(spec.get("protect_hair_gold", False) if protect_hair_gold is None else protect_hair_gold)

    rgba = img.convert("RGBA")
    arr = np.array(rgba, dtype=np.uint8)
    alpha = arr[:, :, 3]
    rgb_f = arr[:, :, :3].astype(np.float32) / 255.0
    r, g, b = rgb_f[:, :, 0], rgb_f[:, :, 1], rgb_f[:, :, 2]

    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    df = mx - mn

    # Vectorized RGB -> HSV (H in [0, 360), S in [0, 1], V in [0, 1])
    h = np.zeros_like(mx)
    nz = df > 1e-5
    mr = nz & (mx == r)
    mg = nz & (mx == g) & (~mr)
    mb = nz & (~mr) & (~mg)
    h[mr] = (60.0 * ((g[mr] - b[mr]) / df[mr])) % 360.0
    h[mg] = (60.0 * ((b[mg] - r[mg]) / df[mg]) + 120.0) % 360.0
    h[mb] = (60.0 * ((r[mb] - g[mb]) / df[mb]) + 240.0) % 360.0
    s = np.where(mx > 1e-5, df / np.maximum(mx, 1e-5), 0.0)
    v = mx

    # Only recolor saturated non-black, non-white pixels (preserves crisp ink lines & white shirts!)
    mask = (alpha >= 16) & (s >= 0.14) & (v >= 0.14)

    if eff_skin:
        # Protect warm anime skin tones (peach/tan/shadow skin: H ~ 10..42 deg, moderate S, R > G > B)
        skin = (
            (h >= 9.0) & (h <= 42.0)
            & (s >= 0.14) & (s <= 0.66)
            & (v >= 0.36)
            & (r > g + 0.04) & (g > b + 0.02)
        )
        mask &= ~skin

    if eff_gold:
        # Protect bright golden/blonde hair tones (H ~ 36..58 deg, bright V)
        gold = (h >= 34.0) & (h <= 60.0) & (s >= 0.25) & (v >= 0.48)
        mask &= ~gold

    h_new = np.where(mask, (h + eff_hue) % 360.0, h)
    s_new = np.where(mask, np.clip(s * eff_sat, 0.0, 1.0), s)
    v_new = np.where(mask, np.clip(v * eff_val, 0.0, 1.0), v)

    # Vectorized HSV -> RGB
    c = v_new * s_new
    x = c * (1.0 - np.abs(((h_new / 60.0) % 2.0) - 1.0))
    m = v_new - c
    sec = np.floor(h_new / 60.0).astype(np.int32) % 6
    rr = np.select([sec == 0, sec == 1, sec == 2, sec == 3, sec == 4, sec == 5], [c, x, 0.0, 0.0, x, c]) + m
    gg = np.select([sec == 0, sec == 1, sec == 2, sec == 3, sec == 4, sec == 5], [x, c, c, x, 0.0, 0.0]) + m
    bb = np.select([sec == 0, sec == 1, sec == 2, sec == 3, sec == 4, sec == 5], [0.0, 0.0, x, c, c, x]) + m

    out = np.empty_like(arr)
    out[:, :, 0] = np.clip(rr * 255.0 + 0.5, 0, 255).astype(np.uint8)
    out[:, :, 1] = np.clip(gg * 255.0 + 0.5, 0, 255).astype(np.uint8)
    out[:, :, 2] = np.clip(bb * 255.0 + 0.5, 0, 255).astype(np.uint8)
    out[:, :, 3] = alpha
    return Image.fromarray(out, "RGBA")


def _dilate_bool_4(mask: np.ndarray) -> np.ndarray:
    p = np.pad(mask, 1, mode="edge")
    return p[0:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, 0:-2] | p[1:-1, 2:]


def defringe_alpha_halo(img: Image.Image, strength: float = 0.65) -> Image.Image:
    """Remove 1-2px bright white/grey anti-alias halos around transparent sprite edges."""
    rgba = np.array(img.convert("RGBA"), dtype=np.uint8)
    alpha = rgba[:, :, 3]
    rgb = rgba[:, :, :3].astype(np.int16)
    mn = rgb.min(axis=2)
    mx = rgb.max(axis=2)
    sat = mx - mn
    bg = alpha < 16
    if not bg.any():
        return Image.fromarray(rgba, "RGBA")
    dil1 = _dilate_bool_4(bg)
    fringe = dil1 & (~bg) & (mn > 150) & (sat < 48)
    if fringe.any():
        k = max(0.15, min(0.95, 1.0 - 0.6 * float(strength)))
        rgba[fringe, :3] = np.clip(rgba[fringe, :3].astype(np.float32) * k, 0, 255).astype(np.uint8)
        rgba[fringe, 3] = np.minimum(rgba[fringe, 3], int(round(255 * (1.0 - 0.35 * strength))))
    # Also clean semi-transparent bright mist pixels (alpha < 90 & bright)
    mist = (alpha > 0) & (alpha < 90) & (mn > 195) & (sat < 35)
    if mist.any():
        rgba[mist, 3] = 0
    return Image.fromarray(rgba, "RGBA")


def check_white_fringe_ratio(img: Image.Image) -> float:
    """Return fraction of border pixels exhibiting bright neutral white-fringe halos (0.0 = spotless)."""
    rgba = np.array(img.convert("RGBA"), dtype=np.uint8)
    alpha = rgba[:, :, 3]
    bg = alpha < 16
    fg = ~bg
    if not fg.any() or not bg.any():
        return 0.0
    border = _dilate_bool_4(bg) & fg
    n_border = int(border.sum())
    if n_border == 0:
        return 0.0
    rgb = rgba[:, :, :3].astype(np.int16)
    mn = rgb.min(axis=2)
    sat = rgb.max(axis=2) - mn
    halo = border & (mn > 215) & (sat < 30) & (alpha < 235)
    return float(halo.sum()) / float(n_border)


def grade_image(
    img: Image.Image,
    *,
    brightness: float = 1.0,
    contrast: float = 1.0,
    saturation: float = 1.0,
    hue_shift: float = 0.0,
    gamma: float = 1.0,
) -> Image.Image:
    """Apply brightness, contrast, saturation, hue shift (-180..180 deg) & gamma preserving alpha."""
    rgba = img.convert("RGBA")
    rgb = rgba.convert("RGB")
    alpha = rgba.getchannel("A")
    if abs(brightness - 1.0) > 1e-3:
        rgb = ImageEnhance.Brightness(rgb).enhance(max(0.1, min(3.0, float(brightness))))
    if abs(contrast - 1.0) > 1e-3:
        rgb = ImageEnhance.Contrast(rgb).enhance(max(0.1, min(3.0, float(contrast))))
    if abs(saturation - 1.0) > 1e-3:
        rgb = ImageEnhance.Color(rgb).enhance(max(0.0, min(3.0, float(saturation))))
    if abs(hue_shift) > 0.5:
        hsv = np.array(rgb.convert("HSV"), dtype=np.uint8)
        shift_u8 = int(round((float(hue_shift) / 360.0) * 255.0)) % 256
        hsv[:, :, 0] = (hsv[:, :, 0].astype(np.int32) + shift_u8) % 256
        rgb = Image.fromarray(hsv, "HSV").convert("RGB")
    if abs(gamma - 1.0) > 1e-3:
        arr = np.array(rgb, dtype=np.float32) / 255.0
        arr = np.power(np.clip(arr, 0.0, 1.0), max(0.2, min(4.0, float(gamma))))
        rgb = Image.fromarray(np.clip(arr * 255.0, 0, 255).astype(np.uint8), "RGB")
    out = rgb.convert("RGBA")
    out.putalpha(alpha)
    return out


def make_seamless_horizontal(img: Image.Image, blend_px: int = 40) -> Image.Image:
    """Premultiplied-alpha seamless horizontal edge wrap for 2048x1024 stages (zero sky smear!)."""
    has_alpha = img.mode == "RGBA"
    arr = np.array(img.convert("RGBA" if has_alpha else "RGB"), dtype=np.uint8)
    h, w, c = arr.shape
    bp = max(4, min(int(blend_px), w // 4))
    out = arr.astype(np.float32).copy()
    falloff = np.maximum(0.0, np.cos(np.linspace(0.0, math.pi / 2.0, bp, dtype=np.float32)))[None, :, None] ** 1.5

    if c == 4:
        a_l = out[:, 0:1, 3:4] / 255.0
        a_r = out[:, w - 1 : w, 3:4] / 255.0
        both_solid = (a_l > 0.25) & (a_r > 0.25)
        pm_l = out[:, 0:1, :3] * a_l
        pm_r = out[:, w - 1 : w, :3] * a_r
        pm_mid = np.where(both_solid, 0.5 * (pm_l + pm_r), 0.0)
        a_mid = np.where(both_solid, 0.5 * (out[:, 0:1, 3:4] + out[:, w - 1 : w, 3:4]), 0.0)
        out[:, :bp, 3:4] += (a_mid - out[:, 0:1, 3:4]) * falloff
        out[:, w - bp :, 3:4] += (a_mid - out[:, w - 1 : w, 3:4]) * falloff[:, ::-1]
        pm_lz = out[:, :bp, :3] * (arr[:, :bp, 3:4].astype(np.float32) / 255.0)
        pm_rz = out[:, w - bp :, :3] * (arr[:, w - bp :, 3:4].astype(np.float32) / 255.0)
        pm_lz += np.where(both_solid, (pm_mid - pm_l) * falloff, 0.0)
        pm_rz += np.where(both_solid, (pm_mid - pm_r) * falloff[:, ::-1], 0.0)
        al_nl = np.clip(out[:, :bp, 3:4] / 255.0, 0.0, 1.0)
        al_nr = np.clip(out[:, w - bp :, 3:4] / 255.0, 0.0, 1.0)
        out[:, :bp, :3] = np.where(al_nl > 0.02, pm_lz / np.maximum(al_nl, 0.02), 0.0)
        out[:, w - bp :, :3] = np.where(al_nr > 0.02, pm_rz / np.maximum(al_nr, 0.02), 0.0)
        return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGBA")

    seam_mid = 0.5 * (arr[:, 0:1].astype(np.float32) + arr[:, w - 1 : w].astype(np.float32))
    out[:, :bp] += (seam_mid - arr[:, 0:1].astype(np.float32)) * falloff
    out[:, w - bp :] += (seam_mid - arr[:, w - 1 : w].astype(np.float32)) * falloff[:, ::-1]
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGB")


def trim_transparent_bbox(img: Image.Image, alpha_thresh: int = 8) -> Image.Image:
    """Crop RGBA image tightly to non-transparent pixels."""
    rgba = img.convert("RGBA")
    arr = np.array(rgba, dtype=np.uint8)
    ys, xs = np.nonzero(arr[:, :, 3] >= alpha_thresh)
    if len(xs) == 0:
        return rgba
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    return rgba.crop((x0, y0, x1, y1))


def auto_calibrate_hd_pose(
    img: Image.Image,
    md_w: int,
    md_h: int,
    *,
    height_scale: float = 1.0,
    foot_y_bias: float = 0.0,
    max_px_h: int = 384,
) -> tuple[Image.Image, dict[str, float]]:
    """Trim transparent margins, cap excessive resolution, and compute 1:1 calibrated MD draw metrics."""
    trimmed = trim_transparent_bbox(img)
    pw, ph = trimmed.size
    if pw <= 0 or ph <= 0:
        return trimmed, {"draw_w": float(md_w), "draw_h": float(md_h), "off_x": 0.0, "off_y": 0.0}

    # Optional sane downscale for huge AI outputs (e.g. 2048px -> ~4x MD height, <= max_px_h)
    target_px_h = max(int(round(md_h * 4.2)), 256)
    target_px_h = min(target_px_h, max_px_h)
    if ph > max_px_h:
        ratio = max_px_h / float(ph)
        trimmed = trimmed.resize((max(1, int(round(pw * ratio))), max_px_h), Image.Resampling.LANCZOS)
        pw, ph = trimmed.size

    aspect = pw / float(max(1, ph))
    draw_h = max(8.0, float(md_h) * float(height_scale))
    draw_w = draw_h * aspect
    # If wide attack pose (e.g. whip/spear) is much wider than tall, fit width softly too
    if md_w > md_h * 1.25 and draw_w > md_w * 1.18:
        draw_w = float(md_w) * float(height_scale)
        draw_h = draw_w / max(0.05, aspect)

    off_x = round((float(md_w) - draw_w) * 0.5, 3)
    off_y = round(float(foot_y_bias), 3)
    return trimmed, {
        "draw_w": round(draw_w, 3),
        "draw_h": round(draw_h, 3),
        "off_x": off_x,
        "off_y": off_y,
    }


# =============================================================================
# 6. Fast Shelf/Skyline Texture Atlas Packer (GPU-Safe <=4096w, 16px-aligned)
# =============================================================================
def pack_atlas_shelf(
    items: list[tuple[str, Image.Image]],
    *,
    max_width: int = 4096,
    padding: int = 2,
) -> tuple[Image.Image, dict[str, tuple[int, int, int, int]]]:
    """Pack named RGBA images into a tight 16px-aligned RGBA atlas PNG + pixel rects `(x0,y0,x1,y1)`."""
    if not items:
        return Image.new("RGBA", (16, 16), (0, 0, 0, 0)), {}

    # Sort tallest first for compact shelf packing
    sorted_items = sorted(items, key=lambda kv: (-kv[1].height, -kv[1].width, kv[0]))
    # Ensure no single sprite exceeds max_width - 2*padding
    clean_items: list[tuple[str, Image.Image]] = []
    for key, im in sorted_items:
        rgba = im.convert("RGBA")
        if rgba.width > max_width - padding * 2:
            sc = (max_width - padding * 2) / float(rgba.width)
            rgba = rgba.resize((max_width - padding * 2, max(1, int(round(rgba.height * sc)))), Image.Resampling.LANCZOS)
        clean_items.append((key, rgba))

    pen_x = padding
    pen_y = padding
    row_h = 0
    used_w = padding
    rects: dict[str, tuple[int, int, int, int]] = {}

    for key, im in clean_items:
        w, h = im.size
        if pen_x + w + padding > max_width and pen_x > padding:
            pen_x = padding
            pen_y += row_h + padding
            row_h = 0
        rects[key] = (pen_x, pen_y, pen_x + w, pen_y + h)
        pen_x += w + padding
        if pen_x > used_w:
            used_w = pen_x
        if h > row_h:
            row_h = h

    total_h = pen_y + row_h + padding
    # Align dimensions to multiples of 16 for optimal GPU texture layout
    atlas_w = ((max(16, used_w) + 15) // 16) * 16
    atlas_h = ((max(16, total_h) + 15) // 16) * 16

    # Safety clamp if total_h > 8192 (rare, e.g. 150 huge 1024px frames): scale all down proportionally
    if atlas_h > 8192:
        sf = math.sqrt(8192.0 / float(atlas_h)) * 0.92
        scaled = [
            (k, im.resize((max(1, int(round(im.width * sf))), max(1, int(round(im.height * sf)))), Image.Resampling.LANCZOS))
            for k, im in clean_items
        ]
        return pack_atlas_shelf(scaled, max_width=max_width, padding=padding)

    atlas = Image.new("RGBA", (atlas_w, atlas_h), (0, 0, 0, 0))
    for key, im in clean_items:
        x0, y0, _, _ = rects[key]
        atlas.paste(im, (x0, y0))
    return atlas, rects
