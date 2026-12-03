"""YYH Character Studio Project Workspace, Original Demo Seeder, Validation, Visual Render & .yyhchar I/O.

100% IP-clean and standalone (ZERO dependency on third-party anime assets!).
Each character project lives in `character_studio/projects/<project_id>/`:
  - character.json     : Profile, 4P CRAM palettes, slot->frame mapping, animations, 181 hitboxes, parametric skills
  - frames/<name>.npy  : 112x112 4-bit indexed sprite frames (0..15)
  - portrait.npy       : 32x32 4-bit indexed HUD portrait
  - kanji.npy          : 32x16 4-bit indexed HUD nameplate
  - voice_bank.bin     : Optional 32 KB Z80 PCM voice/SFX bank
  - build/             : Local compiled ROM & build manifest (never packed into .yyhchar)
"""
from __future__ import annotations

import base64
import io
import json
import re
import shutil
import time
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    Image = ImageDraw = ImageFont = None  # type: ignore[assignment]


def _load_ui_font(size: int = 12) -> ImageFont.ImageFont:
    for fp in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf", r"C:\Windows\Fonts\arial.ttf"):
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                pass
    return ImageFont.load_default()

from .demo_generator import (
    CANGFENG_P1_PALETTE,
    generate_cangfeng_assets,
)
from .m68k_parametric import default_skills_config
from .md_vdp import (
    CANVAS_CENTER_X,
    CANVAS_GROUND_Y,
    CANVAS_H,
    CANVAS_W,
    MAX_BANK_TILES,
    MAX_TILES_HARD,
    MAX_TILES_SAFE,
    analyze_frame_vdp,
    generate_alt_palettes,
    import_png_to_112_canvas,
    indexed_to_rgba,
    render_kanji_nameplate_32x16,
    rgba_to_indexed_exact_or_nearest,
    snap_palette,
)
from .treasure_tables import (
    ANIM_CATALOG,
    ANIM_META_BY_ID,
    parse_animation_table,
    parse_fighter_hitbox_table,
)
from .voice_bank import (
    MAX_BANK_BYTES as VOICE_MAX_BANK_BYTES,
    VOICE_SLOTS,
    compile_project_voice_bank,
    decode_audio_bytes_to_mono_f32,
    default_voices_config,
    encode_mono_f32_to_wav_bytes,
    preview_slot_wav_bytes,
    synthesize_original_slot_wav,
)

STUDIO_DIR = Path(__file__).resolve().parent
REPO_DIR = STUDIO_DIR.parent
PROJECTS_DIR = STUDIO_DIR / "projects"
DEFAULT_ROM_PATH = REPO_DIR / "roms" / "YuYuHakusho_MakyouToitsusen_Japan.md"
DEFAULT_P1_PALETTE = CANGFENG_P1_PALETTE


def sanitize_project_id(raw: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_\-]+", "_", (raw or "").strip().lower()).strip("_")
    return slug[:32] or f"char_{int(time.time()) % 100000}"


def project_dir(pid: str) -> Path:
    return PROJECTS_DIR / sanitize_project_id(pid)


def resolve_base_rom(custom_path: str | None = None) -> Path:
    if custom_path:
        p = Path(custom_path)
        if p.exists():
            return p
    us = REPO_DIR / "user_settings.json"
    if us.exists():
        try:
            d = json.loads(us.read_text(encoding="utf-8"))
            rp = d.get("rom_path") or d.get("last_rom")
            if rp and Path(rp).exists():
                return Path(rp)
        except Exception:
            pass
    if DEFAULT_ROM_PATH.exists():
        return DEFAULT_ROM_PATH
    roms_dir = REPO_DIR / "roms"
    if roms_dir.exists():
        for ext in ("*.md", "*.bin", "*.gen"):
            hits = sorted(roms_dir.glob(ext))
            if hits:
                return hits[0]
    raise FileNotFoundError("未找到原版《幽游白书：魔强统一战》MD ROM，请先在 roms/ 目录放入合法日版 ROM。")


def save_frame_npy(pid: str, frame_name: str, arr: np.ndarray) -> None:
    fdir = project_dir(pid) / "frames"
    fdir.mkdir(parents=True, exist_ok=True)
    np.save(fdir / f"{frame_name}.npy", np.asarray(arr, dtype=np.uint8))


def load_frame_npy(pid: str, frame_name: str) -> np.ndarray:
    fp = project_dir(pid) / "frames" / f"{frame_name}.npy"
    if not fp.exists():
        return np.zeros((CANVAS_H, CANVAS_W), dtype=np.uint8)
    arr = np.load(fp)
    if arr.shape != (CANVAS_H, CANVAS_W):
        out = np.zeros((CANVAS_H, CANVAS_W), dtype=np.uint8)
        h, w = min(CANVAS_H, arr.shape[0]), min(CANVAS_W, arr.shape[1])
        out[:h, :w] = arr[:h, :w]
        return out
    return arr.astype(np.uint8)


def delete_frame_npy(pid: str, frame_name: str) -> bool:
    fp = project_dir(pid) / "frames" / f"{frame_name}.npy"
    if fp.exists():
        fp.unlink()
        return True
    return False


def frame_to_png_b64(arr: np.ndarray, pal: list[list[int]]) -> str:
    im = indexed_to_rgba(arr, pal)
    bio = io.BytesIO()
    im.save(bio, format="PNG")
    return "data:image/png;base64," + base64.b64encode(bio.getvalue()).decode("ascii")


def save_project_json(pid: str, data: dict[str, Any]) -> None:
    pdir = project_dir(pid)
    pdir.mkdir(parents=True, exist_ok=True)
    data["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    (pdir / "character.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_project_json(pid: str) -> dict[str, Any]:
    jp = project_dir(pid) / "character.json"
    if not jp.exists():
        raise FileNotFoundError(f"角色工程不存在: {pid}")
    return json.loads(jp.read_text(encoding="utf-8"))


def delete_project(pid: str) -> bool:
    pdir = project_dir(pid)
    if not pdir.exists():
        return False
    shutil.rmtree(pdir)
    return True


def list_projects() -> list[dict[str, Any]]:
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    out: list[dict[str, Any]] = []
    for sub in sorted(PROJECTS_DIR.iterdir()):
        jp = sub / "character.json"
        if not sub.is_dir() or not jp.exists():
            continue
        try:
            d = json.loads(jp.read_text(encoding="utf-8"))
            fdir = sub / "frames"
            n_frames = len(list(fdir.glob("*.npy"))) if fdir.exists() else 0
            pal = d.get("palettes", {}).get("p1", DEFAULT_P1_PALETTE)
            portrait_b64 = ""
            pp = sub / "portrait.npy"
            if pp.exists():
                portrait_b64 = frame_to_png_b64(np.load(pp), pal)
            out.append({
                "id": sub.name,
                "name": d.get("profile", {}).get("name", sub.name),
                "kanji": d.get("profile", {}).get("kanji", ""),
                "title": d.get("profile", {}).get("title", ""),
                "author": d.get("profile", {}).get("author", "Community"),
                "version": d.get("profile", {}).get("version", "1.0"),
                "n_frames": n_frames,
                "updated_at": d.get("updated_at", ""),
                "portrait_b64": portrait_b64,
                "has_mod_report": (sub / "build" / "mod_report.json").exists(),
            })
        except Exception:
            continue
    return out


def create_original_demo_project(force: bool = False) -> dict[str, Any]:
    """Create the 100% original, IP-clean built-in Demo Fighter: 苍锋 (azure_fang)."""
    pid = "azure_fang"
    pdir = project_dir(pid)
    if (pdir / "character.json").exists() and not force:
        # Seamless upgrade: if existing azure_fang on disk predates Voice Studio, seed its 8 original voices!
        vdir = pdir / "voices"
        if not vdir.exists() or not any(vdir.glob("*.wav")):
            synthesize_default_voices(pid, only_empty=False)
        return load_project_json(pid)

    orig_rom = resolve_base_rom().read_bytes()
    bundle = generate_cangfeng_assets(orig_rom)

    pdir.mkdir(parents=True, exist_ok=True)
    fdir = pdir / "frames"
    if fdir.exists() and force:
        shutil.rmtree(fdir)
    fdir.mkdir(parents=True, exist_ok=True)

    for fname, arr in bundle["frames"].items():
        np.save(fdir / f"{fname}.npy", arr.astype(np.uint8))
    np.save(pdir / "portrait.npy", bundle["portrait"].astype(np.uint8))
    np.save(pdir / "kanji.npy", bundle["kanji"].astype(np.uint8))

    vdir = pdir / "voices"
    if vdir.exists() and force:
        shutil.rmtree(vdir)
    vdir.mkdir(parents=True, exist_ok=True)
    for meta in VOICE_SLOTS:
        sl = meta["slot"]
        (vdir / f"{sl:02d}_{meta['key']}.wav").write_bytes(synthesize_original_slot_wav(sl))
    compile_project_voice_bank(vdir, bundle["data"].get("voices", default_voices_config()), pdir / "voice_bank.bin")

    save_project_json(pid, bundle["data"])
    return bundle["data"]


def create_new_project(
    pid_raw: str,
    *,
    name: str = "新角色",
    kanji: str = "新角",
    title: str = "社区原创斗士",
    author: str = "Community",
    clone_from: str | None = None,
) -> dict[str, Any]:
    """Create a brand-new Studio project (cloned from an existing project like azure_fang, or clean blank starter)."""
    pid = sanitize_project_id(pid_raw or name)
    pdir = project_dir(pid)
    if pdir.exists() and (pdir / "character.json").exists():
        raise FileExistsError(f"角色 ID '{pid}' 已存在，请换一个 ID")

    if clone_from and (project_dir(clone_from) / "character.json").exists():
        src_dir = project_dir(clone_from)
        shutil.copytree(src_dir, pdir, ignore=shutil.ignore_patterns("build"))
        data = load_project_json(pid)
        data["id"] = pid
        data["profile"]["name"] = name
        data["profile"]["kanji"] = kanji[:4]
        data["profile"]["title"] = title
        data["profile"]["author"] = author
        data["profile"]["version"] = "0.1"
        np.save(pdir / "kanji.npy", render_kanji_nameplate_32x16(kanji))
        _ensure_voices_cfg(data)
        save_project_json(pid, data)
        return data

    orig_rom = resolve_base_rom().read_bytes()
    pdir.mkdir(parents=True, exist_ok=True)
    fdir = pdir / "frames"
    fdir.mkdir(parents=True, exist_ok=True)

    # Generate 1 clean neutral pose for blank starter
    bundle = generate_cangfeng_assets(orig_rom)
    starter = bundle["frames"]["idle_1"]
    np.save(fdir / "idle_1.npy", starter)

    slot_map = {str(s): "idle_1" for s in range(1, 156)}
    palettes = generate_alt_palettes(DEFAULT_P1_PALETTE)
    np.save(pdir / "portrait.npy", bundle["portrait"])
    np.save(pdir / "kanji.npy", render_kanji_nameplate_32x16(kanji))

    parsed_anim = parse_animation_table(orig_rom)
    hitboxes = parse_fighter_hitbox_table(orig_rom)
    diag = analyze_frame_vdp(starter)

    data = {
        "schema": "yyh-char-studio-v1",
        "id": pid,
        "profile": {
            "name": name,
            "kanji": kanji[:4],
            "title": title,
            "author": author,
            "version": "0.1",
            "base_template": "slot4_parametric",
            "dizzy_threshold": 48,
            "has_voice_bank": False,
            "notes": "新建空白原创角色工程：可通过界面或 Agent REST API 批量导入动作帧并调整判定框与必杀技。",
        },
        "palettes": palettes,
        "slot_to_frame": slot_map,
        "frames_meta": {"idle_1": {"air": False, "tiles": diag["tiles"], "pieces": diag["pieces"], "edge_clipped": False}},
        "animations": parsed_anim["anims"],
        "hitboxes": hitboxes,
        "skills": default_skills_config(),
        "voices": default_voices_config(),
    }
    save_project_json(pid, data)
    return data


def _ensure_voices_cfg(data: dict[str, Any]) -> list[dict[str, Any]]:
    defaults = default_voices_config()
    existing = {int(c["slot"]): c for c in (data.get("voices") or []) if isinstance(c, dict) and "slot" in c}
    merged: list[dict[str, Any]] = []
    for d in defaults:
        sl = d["slot"]
        cur = dict(d)
        if sl in existing:
            cur.update(existing[sl])
        cur["slot"] = sl
        cur["key"] = d["key"]
        merged.append(cur)
    data["voices"] = merged
    return merged


def _validate_voice_slot(slot: int) -> dict[str, Any]:
    sl = int(slot)
    if sl < 0 or sl >= len(VOICE_SLOTS):
        raise ValueError(f"语音槽位索引 {sl} 超出范围 (0..{len(VOICE_SLOTS) - 1})")
    return VOICE_SLOTS[sl]


def get_project_voices_report(pid: str) -> dict[str, Any]:
    """Compile (or refresh) the project's 32KB Z80 Voice Bank and return full slot diagnostics."""
    pdir = project_dir(pid)
    data = load_project_json(pid)
    vcfg = _ensure_voices_cfg(data)
    vdir = pdir / "voices"
    vdir.mkdir(parents=True, exist_ok=True)
    rep = compile_project_voice_bank(vdir, vcfg, pdir / "voice_bank.bin")
    has_bank = bool(rep.get("has_bank"))
    if data.get("profile", {}).get("has_voice_bank") != has_bank:
        data.setdefault("profile", {})["has_voice_bank"] = has_bank
        save_project_json(pid, data)
    rep["project_id"] = pid
    return rep


def _apply_voice_cfg_patch(slot_cfg: dict[str, Any], patch_cfg: dict[str, Any] | None) -> None:
    if not patch_cfg:
        return
    if "label" in patch_cfg and patch_cfg["label"] is not None:
        slot_cfg["label"] = str(patch_cfg["label"])[:48]
    if "trim_start_ms" in patch_cfg:
        slot_cfg["trim_start_ms"] = max(0, min(10000, int(float(patch_cfg["trim_start_ms"]))))
    if "trim_end_ms" in patch_cfg:
        slot_cfg["trim_end_ms"] = max(0, min(10000, int(float(patch_cfg["trim_end_ms"]))))
    if "gain_db" in patch_cfg:
        slot_cfg["gain_db"] = round(max(-18.0, min(18.0, float(patch_cfg["gain_db"]))), 1)
    if "pitch_semitones" in patch_cfg:
        slot_cfg["pitch_semitones"] = round(max(-12.0, min(12.0, float(patch_cfg["pitch_semitones"]))), 1)
    if "pre_emphasis" in patch_cfg:
        slot_cfg["pre_emphasis"] = round(max(0.0, min(0.5, float(patch_cfg["pre_emphasis"]))), 2)
    if "auto_trim_silence" in patch_cfg:
        slot_cfg["auto_trim_silence"] = bool(patch_cfg["auto_trim_silence"])


def save_voice_slot_wav(
    pid: str,
    slot: int,
    raw_audio_bytes: bytes,
    patch_cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Decode & normalize any uploaded WAV/audio into clean mono PCM16 WAV for `slot`, then rebuild Z80 bank."""
    meta = _validate_voice_slot(slot)
    mono, sr = decode_audio_bytes_to_mono_f32(raw_audio_bytes)
    clean_wav = encode_mono_f32_to_wav_bytes(mono, sr=sr)

    pdir = project_dir(pid)
    vdir = pdir / "voices"
    vdir.mkdir(parents=True, exist_ok=True)
    (vdir / f"{meta['slot']:02d}_{meta['key']}.wav").write_bytes(clean_wav)

    data = load_project_json(pid)
    vcfg = _ensure_voices_cfg(data)
    _apply_voice_cfg_patch(vcfg[meta["slot"]], patch_cfg)
    data.setdefault("profile", {})["has_voice_bank"] = True
    save_project_json(pid, data)
    return get_project_voices_report(pid)


def update_voice_slot_config(pid: str, slot: int, patch_cfg: dict[str, Any]) -> dict[str, Any]:
    """Update non-destructive trim/pitch/gain/pre-emphasis/label settings for `slot` and recompile Z80 bank."""
    meta = _validate_voice_slot(slot)
    data = load_project_json(pid)
    vcfg = _ensure_voices_cfg(data)
    _apply_voice_cfg_patch(vcfg[meta["slot"]], patch_cfg)
    save_project_json(pid, data)
    return get_project_voices_report(pid)


def delete_voice_slot_wav(pid: str, slot: int) -> dict[str, Any]:
    """Remove the WAV file for `slot` and rebuild Z80 voice bank."""
    meta = _validate_voice_slot(slot)
    wp = project_dir(pid) / "voices" / f"{meta['slot']:02d}_{meta['key']}.wav"
    if wp.exists():
        wp.unlink()
    return get_project_voices_report(pid)


def synthesize_default_voices(pid: str, only_empty: bool = False) -> dict[str, Any]:
    """Generate 100% original retro arcade vocal-formant + Qi-blade WAVs for empty or all 8 voice slots."""
    pdir = project_dir(pid)
    vdir = pdir / "voices"
    vdir.mkdir(parents=True, exist_ok=True)
    for meta in VOICE_SLOTS:
        sl = meta["slot"]
        wp = vdir / f"{sl:02d}_{meta['key']}.wav"
        if only_empty and wp.exists():
            continue
        wp.write_bytes(synthesize_original_slot_wav(sl))
    data = load_project_json(pid)
    _ensure_voices_cfg(data)
    data.setdefault("profile", {})["has_voice_bank"] = True
    save_project_json(pid, data)
    return get_project_voices_report(pid)


def get_voice_slot_preview_wav(pid: str, slot: int, mode: str = "dpcm") -> bytes:
    """Render live preview WAV bytes (`mode='dpcm'` authentic MD 4-bit DPCM, or `mode='raw'` 8kHz PCM)."""
    meta = _validate_voice_slot(slot)
    data = load_project_json(pid)
    vcfg = _ensure_voices_cfg(data)
    return preview_slot_wav_bytes(project_dir(pid) / "voices", vcfg[meta["slot"]], meta["slot"], mode=mode)


def validate_project(pid: str) -> dict[str, Any]:
    """Run comprehensive Mega Drive hardware + fighting-game sanity validation (ideal for AI Agent self-healing!)."""
    pdir = project_dir(pid)
    data = load_project_json(pid)
    errors: list[str] = []
    warnings: list[str] = []

    fdir = pdir / "frames"
    disk_frames = {p.stem for p in fdir.glob("*.npy")} if fdir.exists() else set()
    slot_map: dict[str, str] = data.get("slot_to_frame", {})
    used_frames = sorted(set(v for v in slot_map.values() if v))

    missing_frames = [fn for fn in used_frames if fn not in disk_frames]
    if missing_frames:
        errors.append(f"槽位引用了不存在的帧文件: {missing_frames[:8]}")

    total_tiles = 0
    max_frame_tiles = 0
    over_safe: list[str] = []
    over_hard: list[str] = []
    clipped: list[str] = []
    for fn in used_frames:
        if fn not in disk_frames:
            continue
        arr = load_frame_npy(pid, fn)
        d = analyze_frame_vdp(arr)
        total_tiles += d["tiles"]
        max_frame_tiles = max(max_frame_tiles, d["tiles"])
        if d["over_safe_cap"]:
            over_safe.append(f"{fn}({d['tiles']}t)")
        if d["over_hard_cap"]:
            over_hard.append(f"{fn}({d['tiles']}t)")
        if d["edge_clipped"]:
            clipped.append(fn)

    if total_tiles > MAX_BANK_TILES:
        errors.append(f"总瓦片数 {total_tiles} 超出 128KB 硬上限 ({MAX_BANK_TILES})")
    if over_hard:
        warnings.append(f"以下帧超过 60t 硬上限将被裁剪: {over_hard[:8]}")
    elif over_safe:
        warnings.append(f"以下帧超过 56t 建议上限: {over_safe[:8]}")
    if clipped:
        warnings.append(f"以下帧像素紧贴画布边缘: {clipped[:8]}")

    # Check HUD palette safety on p1 (index 0,1 black, index 2 white)
    p1 = data.get("palettes", {}).get("p1", [])
    if len(p1) == 16:
        if p1[2] != [238, 238, 238]:
            warnings.append("1P 调色板 Index #2 不是纯白 (238,238,238)，可能影响原版 HUD 边框文字色彩")

    # Check Z80 Voice Bank stats
    vdir = pdir / "voices"
    voice_slots_filled = sum(
        1 for m in VOICE_SLOTS if (vdir / f"{m['slot']:02d}_{m['key']}.wav").exists()
    )
    vb_path = pdir / "voice_bank.bin"
    voice_bank_bytes = vb_path.stat().st_size if vb_path.exists() else 0
    if voice_bank_bytes > VOICE_MAX_BANK_BYTES:
        errors.append(f"Z80 语音库 {voice_bank_bytes} B 超出 32KB 上限 ({VOICE_MAX_BANK_BYTES})")

    return {
        "ok": len(errors) == 0,
        "project_id": pid,
        "errors": errors,
        "warnings": warnings,
        "stats": {
            "disk_frames": len(disk_frames),
            "used_frames": len(used_frames),
            "total_tiles": total_tiles,
            "max_bank_tiles": MAX_BANK_TILES,
            "bank_kb": round(total_tiles * 32 / 1024.0, 1),
            "max_frame_tiles": max_frame_tiles,
            "animations_count": len(data.get("animations", {})),
            "hitboxes_count": len(data.get("hitboxes", [])),
            "voice_slots_filled": voice_slots_filled,
            "voice_bank_bytes": voice_bank_bytes,
            "voice_max_bytes": VOICE_MAX_BANK_BYTES,
        },
    }


def compute_anim_frame_data(frames: list[dict[str, Any]], hitboxes: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute human & agent friendly Startup / Active / Recovery / Total / MaxDamage stats for an animation."""
    total = 0
    first_atk = -1
    last_atk = -1
    active = 0
    max_dmg = 0
    for fr in frames:
        dur = 8 if fr.get("dur") == 255 else max(1, int(fr.get("dur", 1)))
        hbs = int(fr.get("hb_slot", 0))
        hb = hitboxes[hbs] if 0 <= hbs < len(hitboxes) else None
        if hb and hb.get("attack_boxes"):
            if first_atk < 0:
                first_atk = total + 1
            last_atk = total + dur
            active += dur
            if hb.get("attack_hdr"):
                max_dmg = max(max_dmg, int(hb["attack_hdr"].get("damage", 0)))
        total += dur
    return {
        "keyframes": len(frames),
        "total_frames": total,
        "startup": first_atk if first_atk > 0 else None,
        "active": active if active > 0 else None,
        "recovery": (total - last_atk) if (first_atk > 0 and last_atk < total) else None,
        "max_damage": max_dmg,
    }


def render_contact_sheet_png(pid: str, pal_key: str = "p1", cols: int = 8) -> bytes:
    """Render a crisp labeled contact sheet PNG of all frames in a project (great for Vision Agents!)."""
    data = load_project_json(pid)
    pal = data.get("palettes", {}).get(pal_key, data["palettes"]["p1"])
    fdir = project_dir(pid) / "frames"
    names = sorted(p.stem for p in fdir.glob("*.npy")) if fdir.exists() else []
    if not names:
        im = Image.new("RGB", (256, 64), (16, 20, 36))
        bio = io.BytesIO(); im.save(bio, format="PNG")
        return bio.getvalue()

    cw, ch = 120, 134
    rows = (len(names) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cw + 12, rows * ch + 36), (12, 16, 28))
    dr = ImageDraw.Draw(sheet)
    f_title = _load_ui_font(13)
    f_lbl = _load_ui_font(10)
    dr.text((10, 8), f"{data['profile'].get('name', pid)} — {len(names)} frames ({pal_key.upper()})", fill=(230, 240, 255), font=f_title)
    for i, fn in enumerate(names):
        r, c = divmod(i, cols)
        ox, oy = 6 + c * cw, 32 + r * ch
        dr.rectangle([ox + 2, oy + 2, ox + cw - 3, oy + ch - 3], fill=(20, 26, 44), outline=(50, 68, 108))
        arr = load_frame_npy(pid, fn)
        d = analyze_frame_vdp(arr)
        rgba = indexed_to_rgba(arr, pal)
        sheet.paste(rgba, (ox + 4, oy + 4), rgba)
        # Draw subtle ground line
        dr.line([(ox + 4, oy + 4 + CANVAS_GROUND_Y), (ox + 4 + CANVAS_W, oy + 4 + CANVAS_GROUND_Y)], fill=(40, 160, 110))
        tcol = (248, 113, 113) if d["tiles"] > 60 else ((251, 191, 36) if d["tiles"] > 56 else (110, 231, 183))
        dr.text((ox + 6, oy + ch - 17), f"{fn[:12]} {d['tiles']}t", fill=tcol, font=f_lbl)
    bio = io.BytesIO()
    sheet.save(bio, format="PNG")
    return bio.getvalue()


def render_anim_sheet_png(pid: str, anim_id: str, pal_key: str = "p1", draw_boxes: bool = True, scale: int = 2) -> bytes:
    """Render a strip PNG of an animation's keyframes with Hitboxes/Hurtboxes overlaid (for Vision Agents!)."""
    data = load_project_json(pid)
    pal = data.get("palettes", {}).get(pal_key, data["palettes"]["p1"])
    frames = data.get("animations", {}).get(str(anim_id), [])
    hbs = data.get("hitboxes", [])
    slot_map = data.get("slot_to_frame", {})
    if not frames:
        raise ValueError(f"动画 #{anim_id} 不存在或为空")

    cw, ch = CANVAS_W * scale + 12, CANVAS_H * scale + 34
    sheet = Image.new("RGB", (max(1, len(frames)) * cw + 12, ch + 30), (12, 16, 28))
    dr = ImageDraw.Draw(sheet, "RGBA")
    f_title = _load_ui_font(13)
    f_lbl = _load_ui_font(11)
    cat = ANIM_META_BY_ID.get(int(anim_id), {})
    title = cat.get("name", f"Anim #{anim_id}")
    fd = compute_anim_frame_data(frames, hbs)
    dr.text(
        (10, 6),
        f"#{anim_id} {title} | total={fd['total_frames']}f startup={fd['startup']} active={fd['active']} dmg={fd['max_damage']}",
        fill=(230, 240, 255),
        font=f_title,
    )

    for idx, fr in enumerate(frames):
        ox, oy = 6 + idx * cw, 28
        dr.rectangle([ox + 2, oy + 2, ox + cw - 3, oy + ch - 3], fill=(16, 22, 38), outline=(56, 74, 118))
        hbs_id = int(fr.get("hb_slot", 0))
        hb = hbs[hbs_id] if 0 <= hbs_id < len(hbs) else None
        mslot = hb["meta_slot"] if hb else hbs_id
        fn = slot_map.get(str(mslot), "idle_1")
        arr = load_frame_npy(pid, fn)
        rgba = indexed_to_rgba(arr, pal).resize((CANVAS_W * scale, CANVAS_H * scale), Image.NEAREST)
        sx0, sy0 = ox + 6, oy + 6
        sheet.paste(rgba, (sx0, sy0), rgba)
        dr.line([(sx0, sy0 + CANVAS_GROUND_Y * scale), (sx0 + CANVAS_W * scale, sy0 + CANVAS_GROUND_Y * scale)], fill=(52, 211, 153, 150))

        if draw_boxes and hb:
            def draw_bx(bx: dict[str, int], outline: tuple[int, int, int, int], fill: tuple[int, int, int, int]) -> None:
                cx = CANVAS_CENTER_X + int(bx["cx"])
                cy = CANVAS_GROUND_Y + int(bx["cy"])
                hw, hh = int(bx["hw"]), int(bx["hh"])
                dr.rectangle(
                    [sx0 + (cx - hw) * scale, sy0 + (cy - hh) * scale, sx0 + (cx + hw) * scale, sy0 + (cy + hh) * scale],
                    fill=fill, outline=outline, width=2,
                )
            if hb.get("pushbox"):
                draw_bx(hb["pushbox"], (52, 211, 153, 220), (52, 211, 153, 40))
            for bx in hb.get("hurtboxes") or []:
                draw_bx(bx, (56, 189, 248, 220), (56, 189, 248, 50))
            for bx in hb.get("guard_boxes") or []:
                draw_bx(bx, (245, 158, 11, 200), (245, 158, 11, 35))
            for bx in hb.get("attack_boxes") or []:
                draw_bx(bx, (244, 63, 94, 240), (244, 63, 94, 80))

        dr.text((ox + 8, oy + ch - 22), f"F{idx} {fr['dur']}f hb#{hbs_id} ({fn})", fill=(210, 225, 250))

    bio = io.BytesIO()
    sheet.save(bio, format="PNG")
    return bio.getvalue()


def slice_sprite_sheet_and_import(
    pid: str,
    png_bytes: bytes,
    cols: int,
    rows: int,
    names: list[str],
    *,
    mode: str = "ground",
    target_height: int = 68,
    strip_greenscreen: bool = False,
    auto_fit: bool = True,
) -> list[dict[str, Any]]:
    """Slice a grid sprite sheet (e.g. from AI image generation or Aseprite export) into individual MD frames."""
    cur = load_project_json(pid)
    pal = cur["palettes"]["p1"]
    sheet = Image.open(io.BytesIO(png_bytes)).convert("RGBA")
    sw, sh = sheet.size
    cell_w = sw / max(1, cols)
    cell_h = sh / max(1, rows)

    imported: list[dict[str, Any]] = []
    idx_n = 0
    for r in range(rows):
        for c in range(cols):
            if idx_n >= len(names):
                break
            fname = names[idx_n].strip()
            idx_n += 1
            if not fname:
                continue
            crop = sheet.crop((
                int(round(c * cell_w)),
                int(round(r * cell_h)),
                int(round((c + 1) * cell_w)),
                int(round((r + 1) * cell_h)),
            ))
            bio = io.BytesIO()
            crop.save(bio, format="PNG")
            arr, diag = import_png_to_112_canvas(
                bio.getvalue(),
                pal,
                mode=mode,
                target_height=target_height,
                strip_greenscreen=strip_greenscreen,
                auto_fit=auto_fit,
            )
            save_frame_npy(pid, fname, arr)
            cur.setdefault("frames_meta", {})[fname] = {
                "air": mode == "air",
                "tiles": diag["tiles"],
                "pieces": diag["pieces"],
                "edge_clipped": diag["edge_clipped"],
            }
            imported.append({"name": fname, "diag": diag})

    save_project_json(pid, cur)
    return imported


def export_yyhchar_bytes(pid: str) -> bytes:
    """Package a Studio project into a clean, copyright-free `.yyhchar` community ZIP archive."""
    pdir = project_dir(pid)
    data = load_project_json(pid)
    pal = data["palettes"]["p1"]

    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.writestr("character.json", json.dumps(data, ensure_ascii=False, indent=2))
        fdir = pdir / "frames"
        if fdir.exists():
            for npy in sorted(fdir.glob("*.npy")):
                pb = io.BytesIO()
                indexed_to_rgba(np.load(npy), pal).save(pb, format="PNG")
                zf.writestr(f"frames/{npy.stem}.png", pb.getvalue())
        if (pdir / "portrait.npy").exists():
            pb = io.BytesIO()
            indexed_to_rgba(np.load(pdir / "portrait.npy"), pal).save(pb, format="PNG")
            zf.writestr("portrait.png", pb.getvalue())
        if (pdir / "kanji.npy").exists():
            pb = io.BytesIO()
            indexed_to_rgba(np.load(pdir / "kanji.npy"), pal).save(pb, format="PNG")
            zf.writestr("kanji.png", pb.getvalue())
        vdir = pdir / "voices"
        if vdir.exists():
            for wav in sorted(vdir.glob("*.wav")):
                zf.write(wav, f"voices/{wav.name}")
        if (pdir / "voice_bank.bin").exists():
            zf.write(pdir / "voice_bank.bin", "voice_bank.bin")
    return bio.getvalue()


def import_yyhchar_bytes(zip_bytes: bytes, override_id: str | None = None) -> dict[str, Any]:
    """Import a community `.yyhchar` ZIP package into `character_studio/projects/`."""
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        if "character.json" not in zf.namelist():
            raise ValueError("无效的 .yyhchar 文件：缺少 character.json")
        data = json.loads(zf.read("character.json").decode("utf-8"))
        pid = sanitize_project_id(override_id or data.get("id") or data.get("profile", {}).get("name", "imported"))
        pdir = project_dir(pid)
        fdir = pdir / "frames"
        fdir.mkdir(parents=True, exist_ok=True)
        pal = snap_palette(data.get("palettes", {}).get("p1", DEFAULT_P1_PALETTE))

        frames_meta = data.get("frames_meta", {})
        for member in zf.namelist():
            if member.startswith("frames/") and member.endswith(".png"):
                fname = Path(member).stem
                im = Image.open(io.BytesIO(zf.read(member))).convert("RGBA")
                arr = rgba_to_indexed_exact_or_nearest(im, pal)
                if arr.shape != (CANVAS_H, CANVAS_W):
                    canvas = np.zeros((CANVAS_H, CANVAS_W), dtype=np.uint8)
                    h, w = min(CANVAS_H, arr.shape[0]), min(CANVAS_W, arr.shape[1])
                    canvas[:h, :w] = arr[:h, :w]
                    arr = canvas
                np.save(fdir / f"{fname}.npy", arr)
                diag = analyze_frame_vdp(arr)
                frames_meta.setdefault(fname, {})
                frames_meta[fname].update({
                    "tiles": diag["tiles"],
                    "pieces": diag["pieces"],
                    "edge_clipped": diag["edge_clipped"],
                })

        if "portrait.png" in zf.namelist():
            im = Image.open(io.BytesIO(zf.read("portrait.png"))).convert("RGBA").resize((32, 32), Image.NEAREST)
            np.save(pdir / "portrait.npy", rgba_to_indexed_exact_or_nearest(im, pal))
        else:
            np.save(pdir / "portrait.npy", np.ones((32, 32), dtype=np.uint8))

        if "kanji.png" in zf.namelist():
            im = Image.open(io.BytesIO(zf.read("kanji.png"))).convert("RGBA").resize((32, 16), Image.NEAREST)
            np.save(pdir / "kanji.npy", rgba_to_indexed_exact_or_nearest(im, pal))
        else:
            np.save(pdir / "kanji.npy", render_kanji_nameplate_32x16(data.get("profile", {}).get("kanji", pid)))

        vdir = pdir / "voices"
        extracted_wavs = False
        for member in zf.namelist():
            if member.startswith("voices/") and member.endswith(".wav"):
                vdir.mkdir(parents=True, exist_ok=True)
                (vdir / Path(member).name).write_bytes(zf.read(member))
                extracted_wavs = True

        _ensure_voices_cfg(data)
        if "voice_bank.bin" in zf.namelist():
            (pdir / "voice_bank.bin").write_bytes(zf.read("voice_bank.bin"))
            data.setdefault("profile", {})["has_voice_bank"] = True
        elif extracted_wavs:
            compile_project_voice_bank(vdir, data["voices"], pdir / "voice_bank.bin")
            data.setdefault("profile", {})["has_voice_bank"] = True

        data["id"] = pid
        data["frames_meta"] = frames_meta
        save_project_json(pid, data)
        return data
