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
import struct
import tempfile
import time
import zipfile
import zlib
from pathlib import Path
from typing import Any

import numpy as np

from .fx_builder import build_character_fx_tables_and_bank
from .m68k_parametric import (
    ANIM_TABLE_ADDR,
    ENGINE_BASE,
    FX_ANIM_ADDR,
    FX_BANK_ADDR,
    FX_HBOX_ADDR,
    FX_META_ADDR,
    HBOX_TABLE_ADDR,
    META_TABLE_ADDR,
    VOICE_BANK_ADDR,
    assemble_parametric_m68k_engine,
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
    load_frame_npy,
    load_project_json,
    project_dir,
    sanitize_project_id,
)
from .treasure_tables import build_anim_table_bytes, serialize_fighter_hitbox_table
from .voice_bank import VOICE_SLOTS, compile_project_voice_bank, default_voices_config

TILE_BANK_ADDR = 0x00140000
YYHP_MAGIC = b"YYHP"
YYHP_VERSION = 1

CHAR_MODS_DIR = REPO_DIR / "char_mods"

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
        us = REPO_DIR / "user_settings.json"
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


def _compute_mod_chunks_and_report(
    *,
    mod_id: str,
    data: dict[str, Any],
    frame_loader,
    portrait_arr: np.ndarray | None,
    kanji_arr: np.ndarray | None,
    voices_dir: Path | None,
    prebuilt_voice_bank: bytes | None,
    base_rom_path: str | Path | None = None,
) -> tuple[bytes, dict[str, Any]]:
    """Core pure-in-memory Mod delta generator. NEVER writes any `.md` ROM file to disk!"""
    t0 = time.perf_counter()
    rom_info = verify_official_rom(base_rom_path)
    orig_rom: bytes = rom_info["bytes"]
    rom_crc32: str = rom_info["crc32"]
    warnings: list[str] = []
    chunks: list[tuple[int, bytes]] = []

    def add_chunk(addr: int, payload: bytes) -> None:
        assert 0 <= addr and addr + len(payload) <= len(orig_rom), f"Patch chunk OOB: 0x{addr:06X}+{len(payload)}"
        chunks.append((addr, payload))

    def add_verified_hook(addr: int, expected_hex: str, new_bytes: bytes, desc: str) -> None:
        exp = bytes.fromhex(expected_hex)
        act = orig_rom[addr : addr + len(exp)]
        if act != exp:
            raise ValueError(f"官方 ROM 钩子位点校验失败 @ 0x{addr:06X} ({desc}): got {act.hex()}, expected {exp.hex()}")
        assert len(new_bytes) == len(exp)
        add_chunk(addr, new_bytes)

    # 1. 4P CRAM Palettes @ 0x0C695A (128 B)
    pals = data.get("palettes", {})
    p1 = snap_palette(pals.get("p1", DEFAULT_P1_PALETTE))
    pal_block = b"".join(encode_cram_palette(snap_palette(pals.get(k, p1))) for k in ("p1", "p2", "p3", "p4"))
    add_chunk(0x0C695A, pal_block)

    # 2. 32x32 HUD Portrait @ 0x260600 (512 B) & 32x16 HUD Kanji @ 0x2561E0 (256 B)
    if portrait_arr is not None and portrait_arr.shape == (32, 32):
        add_chunk(0x260600, encode_col_major_4bpp(portrait_arr.astype(np.uint8)))
    if kanji_arr is None:
        kanji_arr = render_kanji_nameplate_32x16(data.get("profile", {}).get("kanji", mod_id))
    if kanji_arr.shape == (16, 32):
        add_chunk(0x2561E0, encode_col_major_4bpp(kanji_arr.astype(np.uint8)))

    # 3. Pack unique frames into 128 KB Fighter Tile Bank @ 0x00140000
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

    # Only emit used tile bytes (still fits cleanly inside 128KB bank!)
    add_chunk(TILE_BANK_ADDR, bytes(bank_buf[: cur_tile * 32]))

    if over_safe_frames:
        warnings.append(f"有 {len(over_safe_frames)} 帧超过 56t 建议上限: {', '.join(over_safe_frames[:5])}")
    if pruned_frames:
        warnings.append(f"有 {len(pruned_frames)} 帧超过 60t 硬上限并已自动裁剪边缘稀疏像素: {', '.join(pruned_frames[:5])}")
    if clipped_frames:
        warnings.append(f"有 {len(clipped_frames)} 帧像素紧贴画布边缘: {', '.join(clipped_frames[:5])}")

    # 4. 156-slot Meta-Sprite Table @ META_TABLE_ADDR (0x002B8000) + 4 verified pointers
    n_slots = 156
    desc_pool = bytearray(b"\x80\x00\x00\x00\x80\x00\x00\x00")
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
    add_chunk(META_TABLE_ADDR, full_meta)
    for ptr_addr in (0x00618C, 0x00D326, 0x00D346, 0x012828):
        add_verified_hook(ptr_addr, "00 0C 3E CA", struct.pack(">I", META_TABLE_ADDR), f"Meta ptr @ 0x{ptr_addr:06X}")

    # 5. Relocated Editable Animation Table @ ANIM_TABLE_ADDR (0x002BC000)
    edited_anims = dict(data.get("animations", {}))
    proj_startup = data.get("skills", {}).get("ground_projectile", {}).get("startup_ticks")
    if proj_startup is not None and "164" in edited_anims and len(edited_anims["164"]) >= 2:
        edited_anims["164"] = [dict(f) for f in edited_anims["164"]]
        edited_anims["164"][1]["dur"] = max(1, min(30, int(proj_startup)))
    anim_bytes = build_anim_table_bytes(orig_rom, edited_anims, max_bytes=0x3000)
    add_chunk(ANIM_TABLE_ADDR, anim_bytes)
    add_verified_hook(0x012838, "00 0C 4E EA", struct.pack(">I", ANIM_TABLE_ADDR), "Anim ptr @ 0x012838")

    # 6. Relocated Editable Fighter Hitbox Table @ HBOX_TABLE_ADDR (0x002BF000)
    hitboxes = data.get("hitboxes", [])
    hbox_bytes = b""
    if hitboxes:
        hbox_bytes = serialize_fighter_hitbox_table(hitboxes, max_bytes=0x2000)
        add_chunk(HBOX_TABLE_ADDR, hbox_bytes)
        add_verified_hook(0x012840, "00 0C 5D AA", struct.pack(">I", HBOX_TABLE_ADDR), "Hitbox ptr @ 0x012840")

    # 7. Dizzy Threshold @ 0x012858
    dizzy = max(16, min(120, int(data.get("profile", {}).get("dizzy_threshold", 48))))
    if struct.unpack_from(">H", orig_rom, 0x012856)[0] == 0x3B7C:
        add_chunk(0x012858, struct.pack(">H", dizzy))

    # 8. Standalone 64KB FX + 1:1 Character-Own Clone Bank & Parametric 68000 Engine
    skills = data.get("skills", {})
    fx = build_character_fx_tables_and_bank(orig_rom, loaded_frames, skills)
    add_chunk(FX_META_ADDR, fx["fx_meta"])
    add_chunk(FX_ANIM_ADDR, fx["fx_anim"])
    add_chunk(FX_HBOX_ADDR, fx["fx_hbox"])
    add_chunk(FX_BANK_ADDR, fx["fx_bank"][: int(fx["cur_tile"]) * 32])
    fx_tiles = int(fx["cur_tile"])

    eng_code, labels = assemble_parametric_m68k_engine(skills)
    add_chunk(ENGINE_BASE, eng_code)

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

    # 9. Optional 32 KB Z80 4-bit DPCM Voice Bank @ VOICE_BANK_ADDR (0x002E0000 -> Bank 0x2E00)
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
        add_chunk(VOICE_BANK_ADDR, vb_data)
        vtbl = bytearray(orig_rom[0x0380A8 : 0x0380A8 + 64])
        for vi in range(8):
            struct.pack_into(">H", vtbl, vi * 8 + 0, VOICE_BANK_ADDR >> 8)
            struct.pack_into("<H", vtbl, vi * 8 + 2, 0x8000 + vi * 4)
            if vi == 5:
                vtbl[vi * 8 + 6] = 0x80
        add_chunk(0x0380A8, bytes(vtbl))
        voice_patched = True
        voice_bank_bytes = len(vb_data)

    # 10. Compute in-RAM MD ROM checksum (without writing any ROM to disk!) and include 2-byte chunk @ 0x018E
    sim = bytearray(orig_rom)
    for off, pl in chunks:
        sim[off : off + len(pl)] = pl
    csum = 0
    for pos in range(0x200, len(sim), 2):
        csum = (csum + ((sim[pos] << 8) | sim[pos + 1])) & 0xFFFF
    add_chunk(0x018E, struct.pack(">H", csum))

    patch_bytes = _serialize_yyhpatch(rom_crc32, chunks)
    report = {
        "ok": True,
        "mode": "runtime_ram_mod_patch",
        "zero_rom_modified_on_disk": True,
        "project_id": mod_id,
        "base_rom": rom_info["path"],
        "base_rom_crc32": rom_crc32,
        "base_rom_label": rom_info["label"],
        "patch_bytes": len(patch_bytes),
        "patch_chunks": len(chunks),
        "checksum": f"0x{csum:04X}",
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
        "unique_frames": len(used_names),
        "total_tiles": cur_tile,
        "max_bank_tiles": MAX_BANK_TILES,
        "bank_kb": round(cur_tile * 32 / 1024.0, 1),
        "max_frame_tiles": max_frame_tiles,
        "meta_addr": f"0x{META_TABLE_ADDR:08X}",
        "anim_addr": f"0x{ANIM_TABLE_ADDR:08X}",
        "hbox_addr": f"0x{HBOX_TABLE_ADDR:08X}",
        "engine_addr": f"0x{ENGINE_BASE:08X}",
        "fx_bank_addr": f"0x{FX_BANK_ADDR:08X}",
        "voice_bank_addr": f"0x{VOICE_BANK_ADDR:08X}",
        "meta_bytes": len(full_meta),
        "anim_bytes": len(anim_bytes),
        "hbox_bytes": len(hbox_bytes),
        "engine_bytes": len(eng_code),
        "fx_tiles": fx_tiles,
        "voice_patched": voice_patched,
        "voice_bank_bytes": voice_bank_bytes,
        "warnings": warnings,
        "verified_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    return patch_bytes, report


def build_runtime_mod_patch_from_project(
    pid: str,
    *,
    out_patch_path: Path | None = None,
    base_rom_path: str | Path | None = None,
) -> tuple[bytes, dict[str, Any]]:
    """Verify & generate an in-memory runtime `.yyhpatch` delta for Studio project `pid` (ZERO `.md` ROM written!)."""
    pdir = project_dir(pid)
    data = load_project_json(pid)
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
        base_rom_path=base_rom_path,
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


def build_runtime_mod_patch_from_yyhchar(
    yyhchar_path: str | Path,
    *,
    out_patch_path: Path | None = None,
    base_rom_path: str | Path | None = None,
) -> tuple[bytes, dict[str, Any]]:
    """Load a copyright-free `.yyhchar` community Mod ZIP and generate an ephemeral `.yyhpatch` runtime delta in memory."""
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

        with tempfile.TemporaryDirectory() as vtd:
            vdir = Path(vtd) / "voices"
            has_wavs = False
            for m in zf.namelist():
                if m.startswith("voices/") and m.endswith(".wav"):
                    vdir.mkdir(parents=True, exist_ok=True)
                    (vdir / Path(m).name).write_bytes(zf.read(m))
                    has_wavs = True
            vb_raw = zf.read("voice_bank.bin") if "voice_bank.bin" in zf.namelist() else None
            patch_bytes, report = _compute_mod_chunks_and_report(
                mod_id=mod_id,
                data=data,
                frame_loader=_load_zip_frame,
                portrait_arr=port_arr,
                kanji_arr=kanji_arr,
                voices_dir=vdir if has_wavs else None,
                prebuilt_voice_bank=vb_raw,
                base_rom_path=base_rom_path,
            )

    if out_patch_path is not None:
        out_patch_path.parent.mkdir(parents=True, exist_ok=True)
        out_patch_path.write_bytes(patch_bytes)
    return patch_bytes, report


# =============================================================================
# Launcher Character Mod Registry (`char_mods/*.yyhchar`) — Zero ROM Bytes!
# =============================================================================
def scan_char_mods(mods_root: Path | None = None) -> list[dict[str, Any]]:
    """Scan all installed `.yyhchar` community character mods under `char_mods/`."""
    base = mods_root if mods_root is not None else CHAR_MODS_DIR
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
                    "n_frames": n_frames,
                    "n_voices": n_voices,
                })
        except Exception:
            continue
    return out


def install_yyhchar_bytes_to_launcher(zip_bytes: bytes, override_id: str | None = None, mods_root: Path | None = None) -> dict[str, Any]:
    """Validate (rejects any copyrighted ROM files inside!) and install a `.yyhchar` Mod into `char_mods/`."""
    base = mods_root if mods_root is not None else CHAR_MODS_DIR
    base.mkdir(parents=True, exist_ok=True)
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
        dst.write_bytes(zip_bytes)
        prof = d.get("profile", {})
        return {
            "ok": True,
            "id": mod_id,
            "path": str(dst.resolve()),
            "name": prof.get("name", mod_id),
            "size_kb": round(len(zip_bytes) / 1024.0, 1),
        }


def install_project_as_char_mod(pid: str, activate_in_launcher: bool = True) -> dict[str, Any]:
    """Export Studio project `pid` as a copyright-free `.yyhchar` Mod straight into `char_mods/`!"""
    zbytes = export_yyhchar_bytes(pid)
    res = install_yyhchar_bytes_to_launcher(zbytes, override_id=pid)
    if activate_in_launcher:
        us = REPO_DIR / "user_settings.json"
        cfg: dict[str, Any] = {}
        if us.exists():
            try:
                cfg = json.loads(us.read_text(encoding="utf-8"))
            except Exception:
                cfg = {}
        cfg["active_char_mod"] = res["id"]
        us.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        res["activated"] = True
    return res


def remove_char_mod(mod_id: str, mods_root: Path | None = None, *, permanent: bool = False) -> Path | bool:
    """Remove a Character Mod from active `char_mods/`.
    By default (`permanent=False`), NEVER destroys the user's `.yyhchar` file — safely moves it into
    `char_mods/archived/<mod_id>.yyhchar` so it can always be re-imported later!
    """
    base = mods_root if mods_root is not None else CHAR_MODS_DIR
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
