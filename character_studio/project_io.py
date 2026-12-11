# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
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
    for fp in (
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/Helvetica.ttc",
    ):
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
from .fx_builder import (
    FX_SPEC_BY_KEY,
    FX_SPRITE_SPECS,
    FX_STYLE_IDS,
    default_fx_config,
    generate_fx_sprite,
    import_png_to_fx_canvas,
    normalize_fx_config,
)
from .m68k_parametric import (
    default_skills_config,
    detect_skill_command_conflicts,
    normalize_skills_commands,
)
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
from .quality_tools import (
    VANILLA_PHYSIQUE_RULERS,
    audit_project_quality,
    autofit_project_hitboxes_data,
    normalize_project_frames_dict,
    scale_all_frames_data,
    transform_indexed_frame,
)
from .treasure_tables import (
    ANIM_CATALOG,
    ANIM_META_BY_ID,
    parse_animation_table,
    parse_fighter_hitbox_table,
)
from .voice_bank import (
    MAX_BANK_BYTES as VOICE_MAX_BANK_BYTES,
    TARGET_SR as VOICE_TARGET_SR,
    VOICE_SLOTS,
    compile_custom_voice_subset,
    compile_project_voice_bank,
    decode_audio_bytes_to_mono_f32,
    decode_dpcm_4bit,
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
    if fp.exists():
        arr = np.load(fp)
        if arr.shape != (CANVAS_H, CANVAS_W):
            out = np.zeros((CANVAS_H, CANVAS_W), dtype=np.uint8)
            h, w = min(CANVAS_H, arr.shape[0]), min(CANVAS_W, arr.shape[1])
            out[:h, :w] = arr[:h, :w]
            return out
        return arr.astype(np.uint8)
    # Zero-disk-storage Vanilla Mod virtual frames: decode live in RAM from player's official ROM!
    from .vanilla_decoder import get_vanilla_fighter_bundle, is_vanilla_frame_name
    if is_vanilla_frame_name(frame_name):
        try:
            data = load_project_json(pid)
            if data.get("project_kind") == "vanilla_mod" and data.get("vanilla_slot") is not None:
                vb = get_vanilla_fighter_bundle(int(data["vanilla_slot"]))
                v_arr = vb["frames"].get(frame_name)
                if v_arr is not None:
                    return v_arr.copy()
        except Exception:
            pass
    return np.zeros((CANVAS_H, CANVAS_W), dtype=np.uint8)


def load_project_portrait_and_kanji(pid: str, data: dict[str, Any] | None = None) -> tuple[np.ndarray | None, np.ndarray | None]:
    """Load 32x32 portrait & 32x16 kanji arrays (disk `.npy` for original chars; in-RAM ROM decode for vanilla_mod)."""
    pdir = project_dir(pid)
    proj = data if data is not None else load_project_json(pid)
    port = np.load(pdir / "portrait.npy").astype(np.uint8) if (pdir / "portrait.npy").exists() else None
    kanji = np.load(pdir / "kanji.npy").astype(np.uint8) if (pdir / "kanji.npy").exists() else None
    if proj.get("project_kind") == "vanilla_mod" and proj.get("vanilla_slot") is not None:
        from .vanilla_decoder import get_vanilla_fighter_bundle
        try:
            vb = get_vanilla_fighter_bundle(int(proj["vanilla_slot"]))
            if port is None:
                port = vb["portrait"]
            if kanji is None:
                kanji = vb["kanji"]
        except Exception:
            pass
    return port, kanji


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
    data = json.loads(jp.read_text(encoding="utf-8"))
    data["skills"] = normalize_skills_commands(data.get("skills"))
    data["fx_config"] = normalize_fx_config(data.get("fx_config"))
    return data


def fx_frames_dir(pid: str) -> Path:
    return project_dir(pid) / "fx_frames"


def has_custom_fx_frame(pid: str, fx_key: str) -> bool:
    if fx_key not in FX_SPEC_BY_KEY:
        return False
    return (fx_frames_dir(pid) / f"{fx_key}.npy").exists()


def load_fx_frame_npy(pid: str, fx_key: str, *, data: dict[str, Any] | None = None) -> tuple[np.ndarray, bool]:
    """Load custom FX frame if saved, else generate procedural FX sprite using project's fx_config style."""
    if fx_key not in FX_SPEC_BY_KEY:
        raise ValueError(f"未知特效槽位: {fx_key}")
    spec = FX_SPEC_BY_KEY[fx_key]
    fp = fx_frames_dir(pid) / f"{fx_key}.npy"
    if fp.exists():
        arr = np.load(fp).astype(np.uint8)
        if arr.shape == (spec["h"], spec["w"]):
            return arr, True
    proj = data if data is not None else load_project_json(pid)
    fxc = normalize_fx_config(proj.get("fx_config"))
    st = fxc["slot_styles"].get(fx_key, fxc["global_style"])
    idx = next((i for i, s in enumerate(FX_SPRITE_SPECS) if s["key"] == fx_key), 0)
    return generate_fx_sprite(fx_key, st, seed=(idx + 1) * 100), False


def save_fx_frame_npy(pid: str, fx_key: str, arr: np.ndarray) -> None:
    if fx_key not in FX_SPEC_BY_KEY:
        raise ValueError(f"未知特效槽位: {fx_key}")
    spec = FX_SPEC_BY_KEY[fx_key]
    a = np.asarray(arr, dtype=np.uint8)
    if a.shape != (spec["h"], spec["w"]):
        raise ValueError(f"特效 {fx_key} 尺寸须为 {spec['w']}x{spec['h']}，收到 {a.shape[1]}x{a.shape[0]}")
    d = fx_frames_dir(pid)
    d.mkdir(parents=True, exist_ok=True)
    np.save(d / f"{fx_key}.npy", a & 0x0F)


def delete_fx_frame_npy(pid: str, fx_key: str) -> bool:
    fp = fx_frames_dir(pid) / f"{fx_key}.npy"
    if fp.exists():
        fp.unlink()
        return True
    return False


def load_all_custom_fx_frames(pid: str) -> dict[str, np.ndarray]:
    out: dict[str, np.ndarray] = {}
    d = fx_frames_dir(pid)
    if not d.exists():
        return out
    for spec in FX_SPRITE_SPECS:
        k = spec["key"]
        fp = d / f"{k}.npy"
        if fp.exists():
            arr = np.load(fp).astype(np.uint8)
            if arr.shape == (spec["h"], spec["w"]):
                out[k] = arr
    return out


def get_project_fx_report(pid: str, pal_key: str = "p1") -> dict[str, Any]:
    """Return fx_config + live PNG previews & metadata for all 8 customizable FX slots."""
    data = load_project_json(pid)
    fxc = normalize_fx_config(data.get("fx_config"))
    pal = data.get("palettes", {}).get(pal_key, data["palettes"]["p1"])
    slots = []
    for spec in FX_SPRITE_SPECS:
        k = spec["key"]
        arr, is_custom = load_fx_frame_npy(pid, k, data=data)
        slots.append({
            "key": k,
            "name": spec["name"],
            "w": spec["w"],
            "h": spec["h"],
            "style": fxc["slot_styles"].get(k, fxc["global_style"]),
            "symmetry": fxc.get("slot_symmetry", {}).get(k, "none"),
            "is_custom": is_custom,
            "preview_b64": frame_to_png_b64(arr, pal),
        })
    return {
        "ok": True,
        "project_id": pid,
        "fx_config": fxc,
        "slots": slots,
    }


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
            pkind = d.get("project_kind", "original")
            vslot = d.get("vanilla_slot")
            fdir = sub / "frames"
            n_frames = len(list(fdir.glob("*.npy"))) if fdir.exists() else 0
            pal = d.get("palettes", {}).get("p1", DEFAULT_P1_PALETTE)
            portrait_b64 = ""
            pp = sub / "portrait.npy"
            if pp.exists():
                portrait_b64 = frame_to_png_b64(np.load(pp), pal)
            elif pkind == "vanilla_mod" and vslot is not None:
                try:
                    from .vanilla_decoder import get_vanilla_fighter_bundle
                    vb = get_vanilla_fighter_bundle(int(vslot))
                    n_frames = vb["n_meta"]
                    portrait_b64 = frame_to_png_b64(vb["portrait"], pal)
                except Exception:
                    n_frames = len(d.get("slot_to_frame", {}))
            out.append({
                "id": sub.name,
                "project_kind": pkind,
                "vanilla_slot": vslot,
                "vanilla_skill_mode": d.get("vanilla_skill_mode"),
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

    # Auto-fit official demo hitboxes directly to Cangfeng's real sprite pixels (S-grade baseline!)
    fitted_hbs, _ = autofit_project_hitboxes_data(bundle["data"], bundle["frames"])
    bundle["data"]["hitboxes"] = fitted_hbs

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
        "project_kind": "original",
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


def _build_vanilla_default_skills(
    bundle: dict[str, Any],
    skill_mode: str = "hybrid",
) -> dict[str, Any]:
    """Initialize modular 7-skill slots for a Vanilla Fighter Skill Mod using valid per-fighter animations
    and zero-conflict default commands (in `hybrid` mode, keeps 100% native moves untouched + 1 ready bonus skill!)."""
    sk = default_skills_config()
    choices = [int(c["id"]) for c in bundle.get("skill_anim_choices") or []]
    anims_map = bundle.get("animations") or {}
    # In Hybrid mode, avoid auto-binding to native hold-to-charge anims (dur==255, e.g. Yusuke Rei-Gun #164)
    # so native chargeable moves keep 100% authentic hold-charge behavior!
    if skill_mode == "hybrid":
        non_hold = [
            a for a in choices
            if not any(int(fr.get("dur", 1)) == 255 for fr in (anims_map.get(str(a)) or []))
        ]
        if non_hold:
            choices = non_hold
    valid_set = set(choices)
    gnd_pool = [a for a in choices if a >= 160] + [a for a in choices if 128 <= a < 144]
    air_pool = [a for a in choices if a in (172, 173, 174, 175, 148, 149, 144)] + gnd_pool
    fallback_gnd = gnd_pool[0] if gnd_pool else 130
    fallback_air = air_pool[0] if air_pool else fallback_gnd

    # Pick valid animation IDs actually present in this official fighter's ROM animation table
    def _pick_anim(pref: int, idx: int, *, is_air: bool = False) -> int:
        if pref in valid_set:
            return pref
        pool = air_pool if is_air else gnd_pool
        return pool[idx % len(pool)] if pool else (fallback_air if is_air else fallback_gnd)

    slot_anim_prefs = {
        "rush_combo": (160, 0, False),
        "ground_projectile": (164, 1, False),
        "air_barrage": (172, 0, True),
        "sky_strike": (166, 2, False),
        "blink_clones": (165, 3, False),
        "fusion_heal": (167, 4, False),
        "super_storm": (170, 5, False),
    }
    for k, (pref, idx, is_air) in slot_anim_prefs.items():
        sk[k]["anim_id"] = _pick_anim(pref, idx, is_air=is_air)

    if skill_mode == "vanilla":
        for v in sk.values():
            v["enabled"] = False
    elif skill_mode == "hybrid":
        # Zero-conflict command motions (NONE of the 11 official fighters use 632 / 33 / 236236 / charge_28 / air 214!)
        hybrid_cmds = {
            "rush_combo":        ("charge_28", "B", False, "rising_upper",    "新增·升龙破空斩"),
            "ground_projectile": ("632",       "B", True,  "projectile_beam", "新增·三向灵能散射"),
            "air_barrage":       ("214",       "B", False, "air_volley",      "新增·空中斜向弹幕"),
            "sky_strike":        ("33",        "B", False, "sky_pillar",      "新增·定点落柱天雷"),
            "blink_clones":      ("632",       "A", False, "blink_assault",   "新增·瞬身绕背夹击"),
            "fusion_heal":       ("33",        "A", False, "nova_burst",      "新增·周身气浪爆破"),
            "super_storm":       ("236236",    "A", False, "super_barrage",   "★ 新增·浮空齐射超杀"),
        }
        for k, (mot, btn, en, beh, nm) in hybrid_cmds.items():
            sk[k]["cmd_motion"] = mot
            sk[k]["cmd_button"] = btn
            sk[k]["enabled"] = en
            sk[k]["behavior"] = beh
            sk[k]["name"] = nm
            if k == "ground_projectile":
                sk[k]["shot_count"] = 3
                sk[k]["sp_cost"] = 14
                sk[k]["damage"] = 12
    return normalize_skills_commands(sk)


def create_vanilla_mod_project(
    pid_raw: str,
    vanilla_slot: int,
    *,
    name: str | None = None,
    title: str | None = None,
    author: str = "Community",
    skill_mode: str = "hybrid",
    base_rom_path: str | None = None,
) -> dict[str, Any]:
    """Create a 100% IP-clean, zero-vanilla-asset Vanilla Fighter Skill/Balance Mod project.

    Reads the official fighter's animations, hitboxes, palettes, and physics live from the player's
    CRC32-verified Official ROM. Writes ONLY pure JSON (`character.json`) to disk — ZERO vanilla
    sprite PNGs, ZERO vanilla portraits, ZERO vanilla voices, ZERO ROM bytes!
    """
    from .vanilla_decoder import get_vanilla_fighter_bundle

    sl = int(vanilla_slot)
    mode = str(skill_mode or "hybrid").strip().lower()
    if mode not in ("vanilla", "hybrid", "replace"):
        mode = "hybrid"

    bundle = get_vanilla_fighter_bundle(sl, base_rom_path=base_rom_path)
    default_pid = f"mod_{bundle['name_en'].lower().replace(' ', '_')}"
    pid = sanitize_project_id(pid_raw or default_pid)
    pdir = project_dir(pid)
    if pdir.exists() and (pdir / "character.json").exists():
        raise FileExistsError(f"工程 ID '{pid}' 已存在，请换一个 ID")

    pdir.mkdir(parents=True, exist_ok=True)
    mode_lbl = {"vanilla": "平衡改版", "hybrid": "技能扩展", "replace": "招式重制"}[mode]
    eff_name = (name or "").strip() or f"{bundle['name_zh']}·{mode_lbl}"
    eff_title = (title or "").strip() or f"原版「{bundle['name_zh']}」技能与平衡 Mod（零原版素材）"

    data = {
        "schema": "yyh-char-studio-v1",
        "project_kind": "vanilla_mod",
        "vanilla_slot": sl,
        "vanilla_name_zh": bundle["name_zh"],
        "vanilla_name_en": bundle["name_en"],
        "vanilla_skill_mode": mode,
        "id": pid,
        "profile": {
            "name": eff_name,
            "kanji": bundle["name_zh"][:4],
            "title": eff_title,
            "author": author,
            "version": "0.1",
            "base_template": f"vanilla_slot_{sl}",
            "dizzy_threshold": bundle["physics"]["dizzy_threshold"],
            "has_voice_bank": False,
            "notes": (
                f"基于玩家本机官方 ROM 实时还原的原版「{bundle['name_zh']}」(Slot {sl}) 技能与平衡工程。"
                "本地工程与导出 .yyhchar 均不包含任何原版贴图、语音或 ROM 字节，仅保存纯技能/帧数/判定/物理配方。"
            ),
        },
        "physics": dict(bundle["physics"]),
        "palettes": bundle["palettes"],
        "slot_to_frame": dict(bundle["slot_to_frame"]),
        "frames_meta": {},
        "animations": bundle["animations"],
        "hitboxes": bundle["hitboxes"],
        "native_move_overrides": {"moves": {}, "fx_hitboxes": {}},
        "skills": _build_vanilla_default_skills(bundle, skill_mode=mode),
        "fx_config": default_fx_config(),
        "voices": default_voices_config(),
    }
    save_project_json(pid, data)
    return data


def project_voice_slot_specs(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Return slot specs for either an Original Character (8 fixed slots) or a Vanilla Mod (all N native ROM voice codes)."""
    if data.get("project_kind") == "vanilla_mod" and data.get("vanilla_slot") is not None:
        from .mod_patcher import ROM_FIGHTER_SLOTS
        vslot = int(data["vanilla_slot"])
        sinfo = ROM_FIGHTER_SLOTS.get(vslot)
        if sinfo:
            out: list[dict[str, Any]] = []
            for idx, vc in enumerate(sinfo["voice_codes"]):
                key = VOICE_SLOTS[idx]["key"] if idx < len(VOICE_SLOTS) else f"extra{idx}"
                out.append({
                    "slot": idx,
                    "key": key,
                    "voice_code": int(vc),
                    "code": f"0x{int(vc):02X}",
                    "name": f"原版轨 #{idx + 1}",
                    "trigger": f"原版 ROM 触发 (0x{int(vc):02X})",
                    "rec_sec": 0.90,
                    "filename": f"{idx:02d}_{key}.wav",
                })
            return out
    return [
        {**m, "filename": f"{m['slot']:02d}_{m['key']}.wav"}
        for m in VOICE_SLOTS
    ]


def _ensure_voices_cfg(data: dict[str, Any]) -> list[dict[str, Any]]:
    specs = project_voice_slot_specs(data)
    base_defaults = {int(d["slot"]): d for d in default_voices_config()}
    existing = {int(c["slot"]): c for c in (data.get("voices") or []) if isinstance(c, dict) and "slot" in c}
    merged: list[dict[str, Any]] = []
    for sp in specs:
        sl = int(sp["slot"])
        cur = dict(base_defaults.get(sl, {
            "slot": sl,
            "key": sp["key"],
            "label": sp["name"],
            "trim_start_ms": 0,
            "trim_end_ms": 0,
            "gain_db": 0.0,
            "pitch_semitones": 0.0,
            "pre_emphasis": 0.25,
            "auto_trim_silence": True,
        }))
        if sl in existing:
            cur.update(existing[sl])
        cur["slot"] = sl
        cur["key"] = sp["key"]
        merged.append(cur)
    data["voices"] = merged
    return merged


def _validate_voice_slot(slot: int, data: dict[str, Any] | None = None) -> dict[str, Any]:
    specs = project_voice_slot_specs(data) if data is not None else [
        {**m, "filename": f"{m['slot']:02d}_{m['key']}.wav"} for m in VOICE_SLOTS
    ]
    sl = int(slot)
    if sl < 0 or sl >= len(specs):
        raise ValueError(f"语音槽位索引 {sl} 超出范围 (0..{len(specs) - 1})")
    return specs[sl]


def get_project_voices_report(pid: str) -> dict[str, Any]:
    """Compile (or refresh) the project's Z80 Voice Bank and return full slot diagnostics.

    For Vanilla Fighter Mods, untouched slots are restored live in volatile RAM from the player's own
    Official ROM (ZERO vanilla audio bytes written to disk or exported in `.yyhchar`!).
    """
    pdir = project_dir(pid)
    data = load_project_json(pid)
    vcfg = _ensure_voices_cfg(data)
    vdir = pdir / "voices"
    vdir.mkdir(parents=True, exist_ok=True)

    if data.get("project_kind") == "vanilla_mod" and data.get("vanilla_slot") is not None:
        from .mod_patcher import ROM_FIGHTER_SLOTS
        from .vanilla_decoder import get_vanilla_fighter_bundle

        vslot = int(data["vanilla_slot"])
        sinfo = ROM_FIGHTER_SLOTS.get(vslot, {})
        specs = project_voice_slot_specs(data)
        native_voices: list[dict[str, Any]] = []
        rom_restored = False
        try:
            vb = get_vanilla_fighter_bundle(vslot)
            native_voices = list(vb.get("voices") or [])
            rom_restored = len(native_voices) > 0
        except Exception:
            native_voices = []

        # Never leave stale binary voice_bank.bin on disk for vanilla_mod (mod_patcher builds custom overrides dynamically)
        stale_vb = pdir / "voice_bank.bin"
        if stale_vb.exists():
            try:
                stale_vb.unlink()
            except Exception:
                pass

        bank_bytes, _slot_to_dir, custom_diags, trimmed_scale = compile_custom_voice_subset(vdir, specs, vcfg)
        custom_count = len(custom_diags)
        native_total_bytes = sum(int(nv.get("bytes", 0)) for nv in native_voices)
        slots_out: list[dict[str, Any]] = []
        for idx, sp in enumerate(specs):
            cfg = vcfg[idx]
            nv = native_voices[idx] if idx < len(native_voices) else {}
            is_custom = idx in custom_diags
            if is_custom:
                cd = custom_diags[idx]
                slots_out.append({
                    **sp,
                    "name": nv.get("name", sp["name"]),
                    "trigger": nv.get("trigger", sp["trigger"]),
                    "role_tag": nv.get("role_tag", "自定义替换"),
                    "label": cfg.get("label", nv.get("name", sp["name"])),
                    "trim_start_ms": cfg.get("trim_start_ms", 0),
                    "trim_end_ms": cfg.get("trim_end_ms", 0),
                    "gain_db": cfg.get("gain_db", 0.0),
                    "pitch_semitones": cfg.get("pitch_semitones", 0.0),
                    "pre_emphasis": cfg.get("pre_emphasis", 0.25),
                    "auto_trim_silence": cfg.get("auto_trim_silence", True),
                    "has_audio": True,
                    "source": "custom",
                    "is_custom": True,
                    "bytes": cd["bytes"],
                    "duration_s": cd["duration_s"],
                    "snr_db": cd["snr_db"],
                    "peaks": cd["peaks"],
                })
            else:
                has_rom = bool(nv and int(nv.get("bytes", 0)) > 0)
                slots_out.append({
                    **sp,
                    "name": nv.get("name", sp["name"]),
                    "trigger": nv.get("trigger", sp["trigger"]),
                    "role_tag": nv.get("role_tag", "原版语音"),
                    "label": nv.get("name", sp["name"]),
                    "trim_start_ms": 0,
                    "trim_end_ms": 0,
                    "gain_db": 0.0,
                    "pitch_semitones": 0.0,
                    "pre_emphasis": 0.25,
                    "auto_trim_silence": True,
                    "has_audio": has_rom,
                    "source": "vanilla_rom" if has_rom else "empty",
                    "is_custom": False,
                    "bytes": int(nv.get("bytes", 0)),
                    "duration_s": float(nv.get("duration_s", 0.0)),
                    "snr_db": None,
                    "peaks": nv.get("peaks", [0.0] * 48),
                })

        has_bank = custom_count > 0
        if data.get("profile", {}).get("has_voice_bank") != has_bank:
            data.setdefault("profile", {})["has_voice_bank"] = has_bank
            save_project_json(pid, data)
        return {
            "ok": True,
            "project_id": pid,
            "is_vanilla_mod": True,
            "vanilla_name": sinfo.get("name_zh", ""),
            "rom_restored": rom_restored,
            "has_bank": has_bank,
            "custom_override_count": custom_count,
            "native_total_bytes": native_total_bytes,
            "custom_bank_bytes": len(bank_bytes),
            "total_bytes": len(bank_bytes) if custom_count > 0 else native_total_bytes,
            "max_bytes": VOICE_MAX_BANK_BYTES,
            "usage_pct": round(len(bank_bytes) * 100.0 / VOICE_MAX_BANK_BYTES, 1) if custom_count > 0 else 0.0,
            "trimmed_scale": trimmed_scale,
            "slots": slots_out,
        }

    rep = compile_project_voice_bank(vdir, vcfg, pdir / "voice_bank.bin")
    has_bank = bool(rep.get("has_bank"))
    if data.get("profile", {}).get("has_voice_bank") != has_bank:
        data.setdefault("profile", {})["has_voice_bank"] = has_bank
        save_project_json(pid, data)
    rep["project_id"] = pid
    rep["is_vanilla_mod"] = False
    for s in rep.get("slots", []):
        s["source"] = "custom" if s.get("has_audio") else "empty"
        s["is_custom"] = bool(s.get("has_audio"))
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
    data = load_project_json(pid)
    meta = _validate_voice_slot(slot, data)
    mono, sr = decode_audio_bytes_to_mono_f32(raw_audio_bytes)
    clean_wav = encode_mono_f32_to_wav_bytes(mono, sr=sr)

    pdir = project_dir(pid)
    vdir = pdir / "voices"
    vdir.mkdir(parents=True, exist_ok=True)
    (vdir / meta["filename"]).write_bytes(clean_wav)

    vcfg = _ensure_voices_cfg(data)
    _apply_voice_cfg_patch(vcfg[meta["slot"]], patch_cfg)
    data.setdefault("profile", {})["has_voice_bank"] = True
    save_project_json(pid, data)
    return get_project_voices_report(pid)


def update_voice_slot_config(pid: str, slot: int, patch_cfg: dict[str, Any]) -> dict[str, Any]:
    """Update non-destructive trim/pitch/gain/pre-emphasis/label settings for `slot` and recompile Z80 bank."""
    data = load_project_json(pid)
    meta = _validate_voice_slot(slot, data)
    vcfg = _ensure_voices_cfg(data)
    _apply_voice_cfg_patch(vcfg[meta["slot"]], patch_cfg)
    save_project_json(pid, data)
    return get_project_voices_report(pid)


def delete_voice_slot_wav(pid: str, slot: int) -> dict[str, Any]:
    """Remove the custom WAV file for `slot` (restoring authentic ROM voice on Vanilla Mods) and refresh."""
    data = load_project_json(pid)
    meta = _validate_voice_slot(slot, data)
    wp = project_dir(pid) / "voices" / meta["filename"]
    if wp.exists():
        wp.unlink()
    return get_project_voices_report(pid)


def synthesize_default_voices(pid: str, only_empty: bool = False) -> dict[str, Any]:
    """Generate 100% original retro arcade vocal-formant + Qi-blade WAVs for empty or all project voice slots."""
    data = load_project_json(pid)
    specs = project_voice_slot_specs(data)
    pdir = project_dir(pid)
    vdir = pdir / "voices"
    vdir.mkdir(parents=True, exist_ok=True)
    for sp in specs:
        sl = int(sp["slot"])
        wp = vdir / sp["filename"]
        if only_empty and wp.exists():
            continue
        wp.write_bytes(synthesize_original_slot_wav(sl % len(VOICE_SLOTS)))
    _ensure_voices_cfg(data)
    data.setdefault("profile", {})["has_voice_bank"] = True
    save_project_json(pid, data)
    return get_project_voices_report(pid)


def get_voice_slot_preview_wav(pid: str, slot: int, mode: str = "dpcm") -> bytes:
    """Render live preview WAV bytes (`mode='dpcm'` authentic MD 4-bit DPCM, or `mode='raw'` 8kHz PCM).

    For Vanilla Fighter Mods, untouched slots decode strictly in volatile RAM from the player's own Official ROM!
    """
    data = load_project_json(pid)
    meta = _validate_voice_slot(slot, data)
    vcfg = _ensure_voices_cfg(data)
    vdir = project_dir(pid) / "voices"
    wp = vdir / meta["filename"]
    if wp.exists():
        return preview_slot_wav_bytes(vdir, vcfg[meta["slot"]], meta["slot"], mode=mode, wav_filename=meta["filename"])
    if data.get("project_kind") == "vanilla_mod" and data.get("vanilla_slot") is not None:
        from .vanilla_decoder import get_vanilla_fighter_bundle
        vb = get_vanilla_fighter_bundle(int(data["vanilla_slot"]))
        nvoices = vb.get("voices") or []
        sl = meta["slot"]
        if 0 <= sl < len(nvoices) and nvoices[sl].get("dpcm_bytes"):
            pcm = decode_dpcm_4bit(nvoices[sl]["dpcm_bytes"])
            return encode_mono_f32_to_wav_bytes(pcm, sr=VOICE_TARGET_SR)
    raise FileNotFoundError(f"语音槽位 #{slot} ({meta['name']}) 尚未上传音频")


def _load_all_project_frames(pid: str) -> dict[str, np.ndarray]:
    data = load_project_json(pid)
    if data.get("project_kind") == "vanilla_mod" and data.get("vanilla_slot") is not None:
        from .vanilla_decoder import get_vanilla_fighter_bundle
        vb = get_vanilla_fighter_bundle(int(data["vanilla_slot"]))
        return {k: v.copy() for k, v in vb["frames"].items()}
    fdir = project_dir(pid) / "frames"
    if not fdir.exists():
        return {}
    return {p.stem: np.load(p).astype(np.uint8) for p in sorted(fdir.glob("*.npy"))}


def transform_project_frame(
    pid: str,
    fname: str,
    *,
    scale: float = 1.0,
    dx: int = 0,
    dy: int = 0,
    align_mode: str = "none",
    flip_x: bool = False,
    anchor: str = "foot",
    target_height: int | None = None,
    max_tiles: int | None = None,
) -> dict[str, Any]:
    """Scale, shift, flip, and/or align a single sprite frame in `pid` and persist it immediately."""
    arr = load_frame_npy(pid, fname)
    new_arr, diag = transform_indexed_frame(
        arr,
        scale=scale,
        dx=dx,
        dy=dy,
        align_mode=align_mode,
        flip_x=flip_x,
        anchor=anchor,
        target_height=target_height,
        max_tiles=max_tiles,
    )
    save_frame_npy(pid, fname, new_arr)
    cur = load_project_json(pid)
    cur.setdefault("frames_meta", {}).setdefault(fname, {})
    cur["frames_meta"][fname].update({
        "tiles": diag["tiles"],
        "pieces": diag["pieces"],
        "edge_clipped": diag["edge_clipped"],
    })
    save_project_json(pid, cur)
    return {
        "ok": True,
        "name": fname,
        "pixels_b64": base64.b64encode(new_arr.tobytes()).decode("ascii"),
        "diag": diag,
    }


def normalize_project_frames(
    pid: str,
    *,
    target_stand_height: int | None = None,
    fix_scale_outliers: bool = True,
    max_tiles_per_frame: int = MAX_TILES_SAFE,
    also_autofit_hitboxes: bool = False,
) -> dict[str, Any]:
    """Batch-normalize alignment (X=56, Y=78) & scale consistency across all frames in `pid`."""
    cur = load_project_json(pid)
    frames_dict = _load_all_project_frames(pid)
    updated, rep = normalize_project_frames_dict(
        cur,
        frames_dict,
        target_stand_height=target_stand_height,
        fix_scale_outliers=fix_scale_outliers,
        max_tiles_per_frame=max_tiles_per_frame,
    )
    for fn, arr in updated.items():
        save_frame_npy(pid, fn, arr)
        d = analyze_frame_vdp(arr)
        cur.setdefault("frames_meta", {}).setdefault(fn, {})
        cur["frames_meta"][fn].update({
            "tiles": d["tiles"],
            "pieces": d["pieces"],
            "edge_clipped": d["edge_clipped"],
        })
    if also_autofit_hitboxes:
        fitted_hbs, hrep = autofit_project_hitboxes_data(cur, updated)
        cur["hitboxes"] = fitted_hbs
        rep["hitboxes_autofit"] = hrep
    save_project_json(pid, cur)
    rep["project_id"] = pid
    return rep


def scale_all_project_frames(
    pid: str,
    *,
    scale_factor: float | None = None,
    target_stand_height: int | None = None,
    max_tiles_per_frame: int = MAX_TILES_SAFE,
    also_autofit_hitboxes: bool = True,
) -> dict[str, Any]:
    """Proportionally rescale EVERY sprite frame in an Original Fighter project and resync all 181 hitboxes."""
    cur = load_project_json(pid)
    if cur.get("project_kind") == "vanilla_mod":
        raise ValueError("原版角色技能 Mod 直读官方 ROM 精灵，不支持全帧缩放")
    frames_dict = _load_all_project_frames(pid)
    updated, rep = scale_all_frames_data(
        cur,
        frames_dict,
        scale_factor=scale_factor,
        target_stand_height=target_stand_height,
        max_tiles_per_frame=max_tiles_per_frame,
    )
    for fn, arr in updated.items():
        save_frame_npy(pid, fn, arr)
        d = analyze_frame_vdp(arr)
        cur.setdefault("frames_meta", {}).setdefault(fn, {})
        cur["frames_meta"][fn].update({
            "tiles": d["tiles"],
            "pieces": d["pieces"],
            "edge_clipped": d["edge_clipped"],
        })
    if also_autofit_hitboxes:
        fitted_hbs, hrep = autofit_project_hitboxes_data(cur, updated)
        cur["hitboxes"] = fitted_hbs
        rep["hitboxes_autofit"] = hrep
    save_project_json(pid, cur)
    rep["project_id"] = pid
    return rep


def autofit_project_hitboxes(
    pid: str,
    *,
    hb_ids: list[int] | None = None,
    layers: list[str] | set[str] | None = None,
) -> dict[str, Any]:
    """Pixel-driven auto-fit for one, selected, or all 181 hitbox entries in `pid`."""
    cur = load_project_json(pid)
    frames_dict = _load_all_project_frames(pid)
    layer_set = {str(x).lower() for x in layers} if layers is not None else None
    fitted_hbs, rep = autofit_project_hitboxes_data(cur, frames_dict, hb_ids=hb_ids, layers=layer_set)
    cur["hitboxes"] = fitted_hbs
    save_project_json(pid, cur)
    rep["project_id"] = pid
    if hb_ids is not None and len(hb_ids) == 1 and 0 <= int(hb_ids[0]) < len(fitted_hbs):
        rep["hitbox"] = fitted_hbs[int(hb_ids[0])]
    else:
        rep["hitboxes"] = fitted_hbs
    return rep


def get_project_quality_audit(pid: str) -> dict[str, Any]:
    """Run quantitative 0..100 quality audit (alignment, scale consistency, hitbox-to-sprite fit, VDP, audio)."""
    pdir = project_dir(pid)
    data = load_project_json(pid)
    if data.get("project_kind") == "vanilla_mod":
        from .mod_patcher import ROM_FIGHTER_SLOTS
        vslot = int(data.get("vanilla_slot", 3))
        smode = str(data.get("vanilla_skill_mode") or "hybrid")
        skills = normalize_skills_commands(data.get("skills"))
        cfls = [c for c in detect_skill_command_conflicts(skills) if c.get("severity") == "warning"] if smode != "vanilla" else []
        hard_errors: list[str] = []
        advisory: list[str] = [c["message"] for c in cfls]
        from .skill_forge import lint_project_skills
        sf_lints = lint_project_skills(data)
        for li in sf_lints:
            if li.get("severity") == "error":
                hard_errors.append(li["message"])
            else:
                advisory.append(li["message"])
        if vslot not in ROM_FIGHTER_SLOTS:
            hard_errors.append(f"无效的原版槽位 vanilla_slot={vslot}")
        if not data.get("hitboxes"):
            hard_errors.append("缺少判定框表 (hitboxes)")
        score = 100 - len(hard_errors) * 35 - min(15, len(advisory) * 5)
        grade = "S" if score >= 95 and not hard_errors else ("A" if score >= 85 and not hard_errors else "B")
        return {
            "ok": len(hard_errors) == 0,
            "project_id": pid,
            "project_kind": "vanilla_mod",
            "score": max(0, score),
            "grade": grade,
            "scores": {
                "vdp_budget": 100,
                "alignment": 100,
                "scale_consistency": 100,
                "hitbox_fit": 100 if data.get("hitboxes") else 0,
                "skills_audio": max(60, 100 - len(advisory) * 10),
            },
            "metrics": {
                "vanilla_slot": vslot,
                "vanilla_name": ROM_FIGHTER_SLOTS.get(vslot, {}).get("name_zh", str(vslot)),
                "vanilla_skill_mode": smode,
                "zero_vanilla_assets_on_disk": not (pdir / "frames").exists(),
                "avg_hurtbox_coverage_pct": 100.0,
                "avg_pushbox_dx_px": 0.0,
            },
            "hard_errors": hard_errors,
            "advisory_warnings": advisory,
            "skill_lint_issues": sf_lints,
        }
    frames_dict = _load_all_project_frames(pid)
    vdir = pdir / "voices"
    v_filled = sum(1 for m in VOICE_SLOTS if (vdir / f"{m['slot']:02d}_{m['key']}.wav").exists())
    vb_path = pdir / "voice_bank.bin"
    vb_bytes = vb_path.stat().st_size if vb_path.exists() else 0
    qa = audit_project_quality(
        pid,
        data,
        frames_dict,
        voice_slots_filled=v_filled,
        voice_bank_bytes=vb_bytes,
        has_portrait=(pdir / "portrait.npy").exists(),
        has_kanji=(pdir / "kanji.npy").exists(),
    )
    from .skill_forge import lint_project_skills
    sf_lints = lint_project_skills(data)
    for li in sf_lints:
        if li.get("severity") == "error":
            qa["hard_errors"].append(li["message"])
            qa["ok"] = False
        else:
            qa["advisory_warnings"].append(li["message"])
    qa["skill_lint_issues"] = sf_lints
    return qa


def validate_project(pid: str) -> dict[str, Any]:
    """Run comprehensive Mega Drive hardware + fighting-game quality validation (strict Agent self-healing gate!)."""
    pdir = project_dir(pid)
    data = load_project_json(pid)
    if data.get("project_kind") == "vanilla_mod":
        from .mod_patcher import ROM_FIGHTER_SLOTS
        errors: list[str] = []
        warnings: list[str] = []
        vslot = int(data.get("vanilla_slot", -1))
        smode = str(data.get("vanilla_skill_mode") or "hybrid")
        if vslot not in ROM_FIGHTER_SLOTS:
            errors.append(f"无效的原版角色槽位 vanilla_slot={vslot}")
        if (pdir / "frames").exists() and any((pdir / "frames").glob("*.npy")):
            warnings.append("原版技能 Mod 工程目录下存在本地 frames/*.npy，导出 .yyhchar 时将自动忽略以保证零原版素材合规。")
        if smode != "vanilla":
            for cfl in detect_skill_command_conflicts(data.get("skills")):
                if cfl.get("severity") == "warning":
                    warnings.append(cfl["message"])
        qa = get_project_quality_audit(pid)
        errors.extend(qa["hard_errors"])
        return {
            "ok": len(errors) == 0,
            "project_id": pid,
            "project_kind": "vanilla_mod",
            "quality_score": qa["score"],
            "quality_grade": qa["grade"],
            "quality_scores": qa["scores"],
            "quality_metrics": qa["metrics"],
            "errors": errors,
            "warnings": warnings,
            "stats": {
                "disk_frames": 0,
                "used_frames": len(data.get("slot_to_frame", {})),
                "total_tiles": 0,
                "max_bank_tiles": MAX_BANK_TILES,
                "bank_kb": 0.0,
                "max_frame_tiles": 0,
                "animations_count": len(data.get("animations", {})),
                "hitboxes_count": len(data.get("hitboxes", [])),
                "voice_slots_filled": len(ROM_FIGHTER_SLOTS.get(vslot, {}).get("voice_codes", ())),
                "voice_bank_bytes": 0,
                "voice_max_bytes": VOICE_MAX_BANK_BYTES,
            },
        }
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
    loaded_frames: dict[str, np.ndarray] = {}
    for fn in used_frames:
        if fn not in disk_frames:
            continue
        arr = load_frame_npy(pid, fn)
        loaded_frames[fn] = arr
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

    # Check custom special-move command conflicts
    cmd_conflicts = detect_skill_command_conflicts(data.get("skills"))
    for cfl in cmd_conflicts:
        if cfl.get("severity") == "warning":
            warnings.append(cfl["message"])

    # Check Z80 Voice Bank stats
    vdir = pdir / "voices"
    voice_slots_filled = sum(
        1 for m in VOICE_SLOTS if (vdir / f"{m['slot']:02d}_{m['key']}.wav").exists()
    )
    vb_path = pdir / "voice_bank.bin"
    voice_bank_bytes = vb_path.stat().st_size if vb_path.exists() else 0
    if voice_bank_bytes > VOICE_MAX_BANK_BYTES:
        errors.append(f"Z80 语音库 {voice_bank_bytes} B 超出 32KB 上限 ({VOICE_MAX_BANK_BYTES})")

    # Run quantitative alignment, scale-consistency & hitbox-to-sprite quality gate!
    qa = audit_project_quality(
        pid,
        data,
        loaded_frames,
        voice_slots_filled=voice_slots_filled,
        voice_bank_bytes=voice_bank_bytes,
        has_portrait=(pdir / "portrait.npy").exists(),
        has_kanji=(pdir / "kanji.npy").exists(),
    )
    errors.extend(qa["hard_errors"])
    warnings.extend(qa["advisory_warnings"])

    return {
        "ok": len(errors) == 0,
        "project_id": pid,
        "quality_score": qa["score"],
        "quality_grade": qa["grade"],
        "quality_scores": qa["scores"],
        "quality_metrics": qa["metrics"],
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
    if data.get("project_kind") == "vanilla_mod" and data.get("vanilla_slot") is not None:
        from .vanilla_decoder import get_vanilla_fighter_bundle
        vb = get_vanilla_fighter_bundle(int(data["vanilla_slot"]))
        names = [fn for fn in sorted(vb["frames"].keys()) if np.any(vb["frames"][fn] > 0)][:64]
    else:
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
    # Prefer live project skill name/input if this animation ID is bound to a modular special move
    for sk in (data.get("skills") or {}).values():
        if isinstance(sk, dict) and int(sk.get("anim_id", -1)) == int(anim_id):
            sk_name = str(sk.get("name") or "").strip()
            sk_in = str(sk.get("input") or "").strip()
            if sk_name:
                title = f"{sk_name} ({sk_in})" if sk_in else sk_name
            break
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
        sdx = int(fr.get("dx", 0)) * scale
        sdy = (int(fr.get("dy", -16)) + 16) * scale
        # Clip shifted sprite cleanly into the tile viewport
        tile_layer = Image.new("RGBA", (CANVAS_W * scale, CANVAS_H * scale), (0, 0, 0, 0))
        tile_layer.paste(rgba, (sdx, sdy), rgba)
        sheet.paste(tile_layer, (sx0, sy0), tile_layer)
        dr.line([(sx0 + CANVAS_CENTER_X * scale, sy0), (sx0 + CANVAS_CENTER_X * scale, sy0 + CANVAS_H * scale)], fill=(148, 163, 184, 70))
        dr.line([(sx0, sy0 + CANVAS_GROUND_Y * scale), (sx0 + CANVAS_W * scale, sy0 + CANVAS_GROUND_Y * scale)], fill=(52, 211, 153, 150))

        if draw_boxes and hb:
            def draw_bx(bx: dict[str, int], outline: tuple[int, int, int, int], fill: tuple[int, int, int, int]) -> None:
                cx = CANVAS_CENTER_X + int(fr.get("dx", 0)) + int(bx["cx"])
                cy = CANVAS_GROUND_Y + (int(fr.get("dy", -16)) + 16) + int(bx["cy"])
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
    preset: str = "standard",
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
                preset=preset,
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
    """Package a Studio project into a clean, copyright-free `.yyhchar` community ZIP archive.

    STRICT COMPLIANCE GATE FOR VANILLA SKILL MODS (`project_kind == 'vanilla_mod'`):
      - Packs ONLY pure JSON configuration (animations, hitboxes, physics, palettes, modular skills)
        + optional 100% user-created custom FX PNGs (`fx_frames/`) and optional user-uploaded original voices!
      - NEVER exports any vanilla ROM sprite PNGs, vanilla portraits, vanilla kanji, or ROM bytes!
    """
    pdir = project_dir(pid)
    data = load_project_json(pid)
    pal = data["palettes"]["p1"]
    is_vanilla = data.get("project_kind") == "vanilla_mod"

    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.writestr("character.json", json.dumps(data, ensure_ascii=False, indent=2))
        if not is_vanilla:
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
        fxdir = pdir / "fx_frames"
        if fxdir.exists():
            for npy in sorted(fxdir.glob("*.npy")):
                if npy.stem in FX_SPEC_BY_KEY:
                    pb = io.BytesIO()
                    indexed_to_rgba(np.load(npy), pal).save(pb, format="PNG")
                    zf.writestr(f"fx_frames/{npy.stem}.png", pb.getvalue())
        vdir = pdir / "voices"
        if vdir.exists():
            for wav in sorted(vdir.glob("*.wav")):
                zf.write(wav, f"voices/{wav.name}")
        if not is_vanilla and (pdir / "voice_bank.bin").exists():
            zf.write(pdir / "voice_bank.bin", "voice_bank.bin")
    return bio.getvalue()


def import_yyhchar_bytes(zip_bytes: bytes, override_id: str | None = None) -> dict[str, Any]:
    """Import a community `.yyhchar` ZIP package (Original Character OR Zero-Asset Vanilla Skill Mod)."""
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        if "character.json" not in zf.namelist():
            raise ValueError("无效的 .yyhchar 文件：缺少 character.json")
        data = json.loads(zf.read("character.json").decode("utf-8"))
        is_vanilla = data.get("project_kind") == "vanilla_mod"
        pid = sanitize_project_id(override_id or data.get("id") or data.get("profile", {}).get("name", "imported"))
        pdir = project_dir(pid)
        pdir.mkdir(parents=True, exist_ok=True)
        pal = snap_palette(data.get("palettes", {}).get("p1", DEFAULT_P1_PALETTE))

        frames_meta = data.get("frames_meta", {})
        if not is_vanilla:
            fdir = pdir / "frames"
            fdir.mkdir(parents=True, exist_ok=True)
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

        fxdir = pdir / "fx_frames"
        for member in zf.namelist():
            if member.startswith("fx_frames/") and member.endswith(".png"):
                fkey = Path(member).stem
                if fkey in FX_SPEC_BY_KEY:
                    spec = FX_SPEC_BY_KEY[fkey]
                    im = Image.open(io.BytesIO(zf.read(member))).convert("RGBA").resize((spec["w"], spec["h"]), Image.NEAREST)
                    fxdir.mkdir(parents=True, exist_ok=True)
                    np.save(fxdir / f"{fkey}.npy", rgba_to_indexed_exact_or_nearest(im, pal))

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
