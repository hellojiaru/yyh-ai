# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Pure-RAM Native Libretro Scenario Runner (Zero BizHawk, Zero ffmpeg).

Executes declarative YYH fighting-game verification scenarios directly on
`hd_client/bin/genesis_plus_gx_hd.{dll,dylib,so}` inside an isolated worker
subprocess. Produces the EXACT same WRAM telemetry schema & PNG screenshots
as `bizhawk_harness.py`, enabling full real-core runtime verification on both
Windows (even without BizHawk/ffmpeg) and macOS (Apple Silicon / Intel).

Zero modified `.md` ROMs are ever written to disk.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from PIL import Image

from .bizhawk_harness import build_default_scenarios, compile_input_macro
from .mod_patcher import (
    ROM_FIGHTER_SLOTS,
    build_multi_mod_runtime_patch,
    build_runtime_mod_patch_from_yyhchar,
    verify_official_rom,
)
from .project_io import REPO_DIR, export_yyhchar_bytes, load_project_json, project_dir
from .video_recorder import (
    GENESIS_CORE_DLL,
    _MD_TO_RETRO_BIT,
    _LibretroMDCore,
    _apply_yyhpatch_to_ram,
    _boot_to_clean_battle,
    _frame_dict_to_mask,
)


def _sanitize_slug(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_-]+", "_", str(name or "sc")).strip("_")
    return s[:48] or "sc"


def _read_sub(core: _LibretroMDCore, base: int) -> dict[str, Any] | None:
    if core.r16(base + 0x04) != 0x0100:
        return None
    attr = core.r16(base + 0x24)
    return {
        "addr": f"0x{base:06X}",
        "x": core.r16(base + 0x40),
        "y": core.r16(base + 0x44),
        "vx": round(core.rs32(base + 0x10) / 65536.0, 3),
        "vy": round(core.rs32(base + 0x14) / 65536.0, 3),
        "bank": f"0x{core.r32(base + 0x20):08X}",
        "cram_line": (attr // 8192) % 4,
        "anim": core.r8(base + 0x5F),
        "team": core.r8(base + 0x6E),
    }


def _count_nine_dragons_pool(core: _LibretroMDCore) -> int:
    """Count active dynamic entities in the Nine Dragons pool ($FF9400..$FF9BFF, 16 slots x 0x80 B)."""
    cnt = 0
    for i in range(16):
        base = 0xFF9400 + i * 0x80
        if core.r16(base + 0x04) == 0x0100 or core.r32(base) != 0:
            cnt += 1
    return cnt


def _run_hiei_absorb_dragon_setup(core: _LibretroMDCore, x1: int, x2: int) -> bool:
    """Drive real 68000 gameplay inputs so Hiei summons Black Dragon and steers it back to absorb into Phase 2.

    Checks WRAM SUB_12 (`0xFF8500`): active (`r16(0xFF8504) == 0x0100`) and
    absorbed aura handler (`r32(0xFF8500) == 0x00013FC8`).
    """
    UP = 1 << _MD_TO_RETRO_BIT["Up"]
    LEFT = 1 << _MD_TO_RETRO_BIT["Left"]
    DOWN = 1 << _MD_TO_RETRO_BIT["Down"]

    # Place P2 far away so the dragon does not hit P2 before steering back to Hiei
    core.w16(0xFF8440, 820)
    core.w16(0xFF9040, 1080)
    core.w16(0xFF8478, 223); core.w16(0xFF847A, 223); core.w16(0xFF84B8, 223)
    core.w16(0xFF9078, 223); core.w16(0xFF907A, 223); core.w16(0xFF90B8, 0)
    core.w8(0xFF8461, 0);    core.w8(0xFF9061, 1)
    core.w8(0xFF8476, 0);    core.w8(0xFF9076, 1)
    for _ in range(10):
        core.step(0, 0)

    # Summon vanilla Black Dragon (2626+B)
    summon_seq = [_frame_dict_to_mask(fr) for fr in compile_input_macro("2626+B", facing_left=False)]
    for m in summon_seq:
        core.step(m, 0)

    # Wait briefly for dragon launch then steer UP -> UP+LEFT -> LEFT -> DOWN+LEFT to circle back onto Hiei
    absorbed = False
    for f in range(260):
        # Check if SUB_12 became Hiei's absorbed Black Dragon aura handler ($00013FC8)
        if core.r16(0xFF8504) == 0x0100 and core.r32(0xFF8500) == 0x00013FC8:
            absorbed = True
            break
        # Steer once dragon head spawns and travels forward a bit
        if f < 22:
            m1 = 0
        elif f < 50:
            m1 = UP
        elif f < 95:
            m1 = LEFT | UP
        elif f < 165:
            m1 = LEFT
        else:
            m1 = LEFT | DOWN
        core.step(m1, 0)

    if absorbed:
        # Wait for Hiei to return cleanly to idle/neutral while preserving Phase-2 aura
        for _ in range(90):
            if core.r8(0xFF845D) == 0x00:
                break
            core.step(0, 0)
        # Reposition fighters to target distance while keeping SUB_12 intact
        core.w16(0xFF8440, x1)
        core.w16(0xFF9040, x2)
        core.w8(0xFF8461, 0)
        core.w8(0xFF9061, 1)
        for _ in range(8):
            core.step(0, 0)
    return absorbed


def _save_rgb_png(rgb_arr: Any, path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgb_arr, mode="RGB").save(path, format="PNG")
    return str(path.resolve())


def _run_worker_job(job: dict[str, Any]) -> dict[str, Any]:
    """Execute all scenarios inside this worker process using pure-RAM Libretro MD core."""
    t0 = time.perf_counter()
    raw_rom = Path(job["official_rom_path"]).read_bytes()
    patch_p = str(job.get("patch_path") or "").strip()
    rom_buf = _apply_yyhpatch_to_ram(raw_rom, Path(patch_p).read_bytes()) if patch_p else bytearray(raw_rom)
    p1_rom_idx = int(job["p1_rom_idx"])
    p2_rom_idx = int(job["p2_rom_idx"])
    stage_id = int(job.get("stage_id", 6))
    shot_root = Path(job["shot_dir"]) if job.get("shot_dir") else None
    if shot_root is not None:
        shot_root.mkdir(parents=True, exist_ok=True)

    LEFT_M = 1 << _MD_TO_RETRO_BIT["Left"]

    core = _LibretroMDCore(rom_buf)
    try:
        clean_state = _boot_to_clean_battle(core, p1_rom_idx, p2_rom_idx, stage_id=stage_id)
        p1_hb_ptr = core.r32(0xFF848C)
        results: list[dict[str, Any]] = []
        any_crashed = False

        for sc in job["scenarios"]:
            core.load_state(clean_state)
            sname = str(sc["name"])
            x1 = 875
            x2 = x1 + int(sc["dist"])

            # Optional real gameplay prerequisite setup (e.g., Hiei Black Dragon absorption into Phase 2)
            prereq = str(sc.get("prerequisite") or "")
            if prereq == "hiei_absorbed_dragon_sub12" and sc.get("setup_absorb_dragon", True):
                _run_hiei_absorb_dragon_setup(core, x1, x2)
            else:
                core.w16(0xFF8440, x1);           core.w16(0xFF9040, x2)
                core.w16(0xFF849C, 0x140);        core.w16(0xFF909C, 0x140)
                core.w16(0xFF8444, 0x140);        core.w16(0xFF9044, 0x140)
                core.w8(0xFF8461, 0);             core.w8(0xFF9061, 1)
                core.w8(0xFF8476, 0);             core.w8(0xFF9076, 1)

            # Set starting HP / SP cleanly
            p1_hp0 = int(sc["p1_hp"])
            p1_sp0 = int(sc["p1_sp"])
            p2_hp0 = int(sc["p2_hp"])
            p2_sp0 = int(sc["p2_sp"])
            core.w16(0xFF8478, p1_hp0); core.w16(0xFF847A, p1_hp0); core.w16(0xFF84B8, p1_sp0)
            core.w16(0xFF9078, p2_hp0); core.w16(0xFF907A, p2_hp0); core.w16(0xFF90B8, p2_sp0)
            for _ in range(10):
                core.step(0, 0)

            # A7: Capture exact pre-input WRAM conditions so cross-backend comparison is 100% transparent!
            x1_pre = core.r16(0xFF8440)
            x2_pre = core.r16(0xFF9040)
            y1_pre = core.r16(0xFF8444)
            y2_pre = core.r16(0xFF9044)
            opt_hex = "".join(f"{core.r8(0xFFA050 + o):02X}" for o in range(20))
            backend_conditions = {
                "backend": "native_libretro",
                "init_state_source": "fresh_boot_ram_reset",
                "coord_unit": "md_world_px_u16 (0xFF8440 / 0xFF9040)",
                "p1_rom_idx": p1_rom_idx,
                "p2_rom_idx": p2_rom_idx,
                "p1_fighter_id_ram": core.r16(0xFF8420),
                "p2_fighter_id_ram": core.r16(0xFF9020),
                "p1_slot_ram": core.r8(0xFFA100),
                "p2_slot_ram": core.r8(0xFFA103),
                "stage_id": core.r8(0xFFA061),
                "requested_distance": int(sc["dist"]),
                "x1_written": x1,
                "x2_written": x2,
                "x1_pre_input": x1_pre,
                "x2_pre_input": x2_pre,
                "dx_pre_input": x2_pre - x1_pre,
                "y1_pre_input": y1_pre,
                "y2_pre_input": y2_pre,
                "p1_facing_pre_input": core.r8(0xFF8461),
                "p2_facing_pre_input": core.r8(0xFF9061),
                "p1_anim_pre_input": core.r8(0xFF845F),
                "p2_anim_pre_input": core.r8(0xFF905F),
                "p1_hp_start": p1_hp0,
                "p2_hp_start": p2_hp0,
                "difficulty_ram": core.r8(0xFFA05B),
                "options_ram_hex": opt_hex,
                "settle_frames": 10,
                "wram_clock_a010": core.r16(0xFFA010),
                "wram_clock_a012": core.r16(0xFFA012),
                "input_start_frame": int(sc.get("p1_delay", 0)),
                "input_len_frames": len(sc["p1_seq"]),
            }

            phase2_sub12_active_before = (
                core.r16(0xFF8504) == 0x0100 and core.r32(0xFF8500) == 0x00013FC8
            )
            phase2_sub12_consumed = False
            nine_dragons_spawned = 0

            p1_masks = [_frame_dict_to_mask(fr) for fr in sc["p1_seq"]]
            p2_masks = [_frame_dict_to_mask(fr) for fr in sc["p2_seq"]]
            trig_dist = int(sc.get("trig_dist", -1))
            p1_delay = int(sc.get("p1_delay", 0))
            p2_delay = int(sc.get("p2_delay", 0))
            hold_back_after_p1 = bool(sc.get("hold_back_after_p1", False))

            states_seen: list[str] = []
            states_set: set[int] = set()
            state_counts: dict[str, int] = {}
            anims_seen: list[int] = []
            anims_set: set[int] = set()
            anim_counts: dict[str, int] = {}
            p2_states_seen: list[str] = []
            p2_states_set: set[int] = set()
            tags_seen: list[str] = []
            tags_set: set[int] = set()

            max_scanline_est = 0
            p1_hp_min = p1_hp0
            p1_sp_min = p1_sp0
            p1_sp_max = p1_sp0
            p2_hp_min = p2_hp0
            last_p2_hp = p2_hp0
            p2_hit_drops = 0
            hit_frame_rel: int | None = None
            hit_frame_abs: int | None = None
            hit_frame_since_input: int | None = None
            hit_p1_x: int | None = None
            hit_p2_x: int | None = None
            hit_wram_clock_a010: int | None = None
            hit_wram_clock_a012: int | None = None
            peak_subs = 0
            peak_snap: list[dict[str, Any]] = []
            mid_snap: list[dict[str, Any]] = []
            peak_frame = -1
            active_frame = -1
            crashed = False
            crash_pc = "0x000000"
            reflected = False
            p2_proj_seen = False
            p2_proj_was_enemy: set[int] = set()

            move_started_frame = -1
            earliest_actionable_frame: int | None = None
            earliest_guard_frame: int | None = None
            guard_proof_verified = False
            p2_attacked = False
            obs_frames_completed = 0

            capture_burst_n = max(0, min(90, int(sc.get("capture_frame_burst", 0))))
            burst_frames: list[dict[str, Any]] = []

            shots_out: dict[str, str] = {}
            shot_a_done = shot_m_done = shot_h_done = False

            p1_started = (trig_dist < 0 and p1_delay == 0)
            p1_i = 0
            p2_i = 0
            obs_total = max(len(p1_masks), len(p2_masks)) + int(sc["obs"])

            for f in range(1, obs_total + 1):
                obs_frames_completed = f
                if not p1_started:
                    if trig_dist >= 0:
                        gx = core.r16(0xFF8440)
                        for pb in (0xFF9100, 0xFF9200, 0xFF9300):
                            if core.r16(pb + 0x04) == 0x0100 and core.rs32(pb + 0x10) < 0:
                                dx = core.r16(pb + 0x40) - gx
                                if 32 <= dx <= trig_dist:
                                    p1_started = True
                                    break
                    elif f > p1_delay:
                        p1_started = True

                if p1_started and p1_i < len(p1_masks):
                    m1 = p1_masks[p1_i]
                    p1_i += 1
                elif hold_back_after_p1 and p1_started and p1_i >= len(p1_masks):
                    m1 = LEFT_M
                else:
                    m1 = 0

                p2_started = f > p2_delay
                if p2_started and p2_i < len(p2_masks):
                    m2 = p2_masks[p2_i]
                    p2_i += 1
                else:
                    m2 = 0

                core.step(m1, m2)

                # Sanity / crash guard: fighter slots must stay alive in WRAM
                if core.r16(0xFF8404) == 0x0000 and core.r16(0xFF9004) == 0x0000:
                    crashed = True
                    crash_pc = "0x000200"
                    break

                st1 = core.r8(0xFF845D)
                an1 = core.r8(0xFF845F)
                tg1 = core.r8(0xFF844C)
                st2 = core.r8(0xFF905D)
                if st2 >= 0x03 and st2 not in (0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0A, 0x0C, 0x0D, 0x0E, 0x10, 0x11):
                    p2_attacked = True

                st1_hex = f"0x{st1:02X}"
                state_counts[st1_hex] = state_counts.get(st1_hex, 0) + 1
                anim_counts[str(an1)] = anim_counts.get(str(an1), 0) + 1
                if st1 != 0 and st1 not in states_set:
                    states_set.add(st1)
                    states_seen.append(st1_hex)
                if st1 != 0 and an1 not in anims_set:
                    anims_set.add(an1)
                    anims_seen.append(an1)
                if st2 not in p2_states_set:
                    p2_states_set.add(st2)
                    p2_states_seen.append(f"0x{st2:02X}")
                if tg1 != 0 and tg1 not in tags_set:
                    tags_set.add(tg1)
                    tags_seen.append(f"0x{tg1:02X}")

                # Track earliest actionable frame (estimated) vs verified guard frame (ONLY with real opponent attack!)
                if move_started_frame < 0 and st1 >= 0x03:
                    move_started_frame = f
                elif move_started_frame > 0 and earliest_actionable_frame is None:
                    if st1 in (0x00, 0x01, 0x02, 0x04) and f > move_started_frame + 2:
                        earliest_actionable_frame = f - move_started_frame
                if move_started_frame > 0 and p2_attacked and st1 in (0x10, 0x11) and earliest_guard_frame is None:
                    earliest_guard_frame = f - move_started_frame
                    guard_proof_verified = True

                # Optional per-frame runtime PNG burst for L04 side-by-side playback comparison
                if capture_burst_n > 0 and move_started_frame > 0 and len(burst_frames) < capture_burst_n:
                    if shot_root is not None:
                        bf_path = _save_rgb_png(
                            core.latest_rgb,
                            shot_root / f"{sname}_seq_{len(burst_frames):03d}.png",
                        )
                        burst_frames.append({
                            "tick": f - move_started_frame,
                            "p1_anim": an1,
                            "p1_state": st1_hex,
                            "path": bf_path,
                        })

                # Phase-2 SUB_12 consumption & Nine Dragons dynamic pool count
                if phase2_sub12_active_before and not phase2_sub12_consumed:
                    if not (core.r16(0xFF8504) == 0x0100 and core.r32(0xFF8500) == 0x00013FC8):
                        phase2_sub12_consumed = True
                ctrl_spawned = core.r8(0xFF854D) if (core.r16(0xFF8504) == 0x0100 and tg1 == 0x86) else 0
                pool_cnt = _count_nine_dragons_pool(core)
                nine_dragons_spawned = max(nine_dragons_spawned, ctrl_spawned, pool_cnt)

                # Track P1 sub-objects
                cur_subs: list[dict[str, Any]] = []
                for sb in (0xFF8500, 0xFF8600, 0xFF8700):
                    info = _read_sub(core, sb)
                    if info:
                        cur_subs.append(info)
                act_subs_total = len(cur_subs)
                for pb in (0xFF9100, 0xFF9200, 0xFF9300):
                    if core.r16(pb + 0x04) == 0x0100:
                        act_subs_total += 1
                est_line_px = 144 + act_subs_total * 40
                if est_line_px > max_scanline_est:
                    max_scanline_est = est_line_px

                if len(cur_subs) > peak_subs:
                    peak_subs = len(cur_subs)
                    peak_snap = cur_subs
                    peak_frame = f
                    shot_a_done = False
                    shot_m_done = False
                elif len(cur_subs) == peak_subs and peak_subs > 0 and f == peak_frame + 2:
                    peak_snap = cur_subs
                    if shot_root and not shot_a_done:
                        shots_out["active"] = _save_rgb_png(core.latest_rgb, shot_root / f"{sname}_active.png")
                        shot_a_done = True
                elif len(cur_subs) == peak_subs and peak_subs > 0 and f == peak_frame + 8:
                    mid_snap = cur_subs
                    if shot_root and not shot_m_done:
                        shots_out["mid"] = _save_rgb_png(core.latest_rgb, shot_root / f"{sname}_mid.png")
                        shot_m_done = True

                if st1 >= 0x03 and active_frame < 0:
                    active_frame = f
                if shot_root and active_frame > 0 and f == active_frame + 10 and not shot_a_done:
                    shots_out["active"] = _save_rgb_png(core.latest_rgb, shot_root / f"{sname}_active.png")
                    shot_a_done = True
                if shot_root and active_frame > 0 and f == active_frame + 18 and not shot_m_done:
                    shots_out["mid"] = _save_rgb_png(core.latest_rgb, shot_root / f"{sname}_mid.png")
                    shot_m_done = True

                # Reflection & P2 projectile tracking
                for pb in (0xFF9100, 0xFF9200, 0xFF9300):
                    info = _read_sub(core, pb)
                    if info:
                        if info["team"] == 2 and info["vx"] < 0:
                            p2_proj_was_enemy.add(pb)
                            p2_proj_seen = True
                        elif pb in p2_proj_was_enemy and info["team"] == 1 and info["vx"] > 0:
                            reflected = True
                            if shot_root and not shot_m_done:
                                shots_out["mid"] = _save_rgb_png(core.latest_rgb, shot_root / f"{sname}_mid.png")
                                shot_m_done = True

                hp1 = core.rs16(0xFF8478)
                sp1 = core.r16(0xFF84B8)
                hp2 = core.rs16(0xFF9078)
                if hp1 < p1_hp_min:
                    p1_hp_min = hp1
                if sp1 < p1_sp_min:
                    p1_sp_min = sp1
                if sp1 > p1_sp_max:
                    p1_sp_max = sp1
                if hp2 < last_p2_hp:
                    p2_hit_drops += 1
                    if hit_frame_rel is None:
                        hit_frame_rel = f
                        hit_frame_abs = 10 + f
                        hit_frame_since_input = f - p1_delay
                        hit_p1_x = core.r16(0xFF8440)
                        hit_p2_x = core.r16(0xFF9040)
                        hit_wram_clock_a010 = core.r16(0xFFA010)
                        hit_wram_clock_a012 = core.r16(0xFFA012)
                    last_p2_hp = hp2
                    if shot_root and not shot_h_done:
                        shots_out["hit"] = _save_rgb_png(core.latest_rgb, shot_root / f"{sname}_hit.png")
                        shot_h_done = True
                if hp2 < p2_hp_min:
                    p2_hp_min = hp2

            if shot_root and "active" not in shots_out:
                shots_out["active"] = _save_rgb_png(core.latest_rgb, shot_root / f"{sname}_active.png")

            p1_hp_end = core.rs16(0xFF8478)
            p2_hp_end = core.rs16(0xFF9078)
            if crashed:
                any_crashed = True

            # Pairwise distances between P1 sub-objects
            def _pair_dists(snap: list[dict[str, Any]]) -> list[float]:
                ds: list[float] = []
                for i in range(len(snap)):
                    for j in range(i + 1, len(snap)):
                        dx = float(snap[i]["x"]) - float(snap[j]["x"])
                        dy = float(snap[i]["y"]) - float(snap[j]["y"])
                        ds.append(round((dx * dx + dy * dy) ** 0.5, 1))
                return ds

            shot_list = [shots_out[k] for k in ("active", "mid", "hit") if k in shots_out]
            results.append({
                "case_id": sc.get("case_id") or sname,
                "name": sname,
                "crashed": crashed,
                "crash_pc": crash_pc,
                "p1_states_seen": states_seen,
                "p1_anims_seen": anims_seen,
                "p1_state_frame_counts": state_counts,
                "p1_anim_frame_counts": anim_counts,
                "p2_states_seen": p2_states_seen,
                "p1_custom_tags_seen": tags_seen,
                "peak_p1_sub_objs": peak_subs,
                "max_scanline_est_px": max_scanline_est,
                "sub_objs_peak_snap": peak_snap,
                "sub_objs_mid_snap": mid_snap,
                "peak_pairwise_dists_px": _pair_dists(peak_snap),
                "mid_pairwise_dists_px": _pair_dists(mid_snap),
                "p1_hp_start": p1_hp0,
                "p1_hp_min": p1_hp_min,
                "p1_hp_end": p1_hp_end,
                "p1_sp_start": p1_sp0,
                "p1_sp_min": p1_sp_min,
                "p1_sp_max": p1_sp_max,
                "p2_hp_start": p2_hp0,
                "p2_hp_min": p2_hp_min,
                "p2_hp_end": p2_hp_end,
                "p2_damage_dealt": p2_hp0 - p2_hp_min,
                "p2_hit_drops": p2_hit_drops,
                "hit_frame_rel": hit_frame_rel,
                "hit_frame_abs": hit_frame_abs,
                "hit_frame_since_input": hit_frame_since_input,
                "hit_p1_x": hit_p1_x,
                "hit_p2_x": hit_p2_x,
                "hit_dx": (hit_p2_x - hit_p1_x) if (hit_p1_x is not None and hit_p2_x is not None) else None,
                "hit_wram_clock_a010": hit_wram_clock_a010,
                "hit_wram_clock_a012": hit_wram_clock_a012,
                "reflected_detected": reflected,
                "p2_projectile_seen": p2_proj_seen,
                "distance": int(sc["dist"]),
                "backend_conditions": backend_conditions,
                "move_started_frame": move_started_frame,
                "obs_frames_completed": obs_frames_completed,
                "earliest_actionable_frame": earliest_actionable_frame,
                "earliest_guard_frame": earliest_guard_frame,
                "guard_proof_verified": guard_proof_verified,
                "phase2_sub12_active_before": phase2_sub12_active_before,
                "phase2_sub12_consumed": phase2_sub12_consumed,
                "nine_dragons_spawned": nine_dragons_spawned,
                "z80_voice_frames": 0,  # Libretro WRAM API does not expose Z80 SRAM directly; reported honestly
                "screenshots": shot_list,
                "screenshots_by_stage": shots_out,
                "burst_frames": burst_frames,
            })

        return {
            "ok": not any_crashed,
            "backend": "native_libretro",
            "crashed": any_crashed,
            "p1_rom_idx": p1_rom_idx,
            "p2_rom_idx": p2_rom_idx,
            "hitbox_ptr": f"0x{p1_hb_ptr:08X}",
            "total_z80_voice_frames": 0,
            "elapsed_sec": round(time.perf_counter() - t0, 2),
            "scenarios": results,
        }
    finally:
        core.close()


def run_native_scenarios(
    pid: str,
    *,
    scenarios: list[dict[str, Any]] | None = None,
    opponent_slot: int | None = None,
    opponent_mod_id: str | None = None,
    screenshot_dir: str | Path | None = None,
    stage_id: int = 6,
    base_rom: str | Path | None = None,
    timeout_sec: int = 120,
    vanilla_baseline: bool = False,
    baseline_project_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run declarative combat scenarios on real pure-RAM Libretro MD core (zero BizHawk, zero ffmpeg)."""
    if not GENESIS_CORE_DLL.is_file():
        raise FileNotFoundError(f"未找到原生 MD 核心动态库: {GENESIS_CORE_DLL}")

    proj = load_project_json(pid)
    rom_info = verify_official_rom(base_rom)
    is_vanilla = proj.get("project_kind") == "vanilla_mod" and proj.get("vanilla_slot") is not None
    p1_slot = int(proj["vanilla_slot"]) if is_vanilla else 3
    p1_rom_idx = ROM_FIGHTER_SLOTS[p1_slot]["rom_idx"]

    if opponent_mod_id:
        opp_proj = load_project_json(opponent_mod_id)
        opp_is_vanilla = opp_proj.get("project_kind") == "vanilla_mod" and opp_proj.get("vanilla_slot") is not None
        opp_slot = int(opp_proj["vanilla_slot"]) if opp_is_vanilla else (1 if p1_slot == 3 else 3)
        if opp_slot == p1_slot:
            raise ValueError(f"P1 ({pid}) 与 P2 对手 Mod ({opponent_mod_id}) 占用了相同原版槽位 slot={p1_slot}")
    elif opponent_slot is None:
        opp_slot = 1 if p1_slot == 3 else 3
    else:
        opp_slot = max(0, min(10, int(opponent_slot)))
    p2_rom_idx = ROM_FIGHTER_SLOTS[opp_slot]["rom_idx"]

    raw_scenarios = scenarios if (isinstance(scenarios, list) and len(scenarios) > 0) else build_default_scenarios(proj)
    shot_root = (
        Path(screenshot_dir).resolve()
        if screenshot_dir is not None
        else (project_dir(pid) / "build" / "native_shots").resolve()
    )
    shot_root.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix=f"yyh_native_{pid}_") as td:
        stage_dir = Path(td)
        patch_path_str = ""
        patch_rep: dict[str, Any] = {"patch_bytes": 0, "zero_rom_modified_on_disk": True}
        if isinstance(baseline_project_data, dict):
            # Round 5: Replay frozen round-start baseline snapshot in RAM (zero disk ROM edits!)
            pkg_path = stage_dir / f"{pid}_baseline.yyhchar"
            pkg_path.write_bytes(export_yyhchar_bytes(pid, proj_override=baseline_project_data))
            patch_path = stage_dir / f"{pid}_baseline.yyhpatch"
            _, patch_rep = build_runtime_mod_patch_from_yyhchar(
                pkg_path,
                out_patch_path=patch_path,
                base_rom_path=rom_info["path"],
            )
            patch_path_str = str(patch_path)
        elif not vanilla_baseline:
            pkg_path = stage_dir / f"{pid}.yyhchar"
            pkg_path.write_bytes(export_yyhchar_bytes(pid))
            patch_path = stage_dir / f"{pid}.yyhpatch"
            if opponent_mod_id:
                opp_pkg_path = stage_dir / f"{opponent_mod_id}.yyhchar"
                opp_pkg_path.write_bytes(export_yyhchar_bytes(opponent_mod_id))
                _, patch_rep = build_multi_mod_runtime_patch(
                    [(p1_slot, pkg_path), (opp_slot, opp_pkg_path)],
                    out_patch_path=patch_path,
                    base_rom_path=rom_info["path"],
                )
            else:
                _, patch_rep = build_runtime_mod_patch_from_yyhchar(
                    pkg_path,
                    out_patch_path=patch_path,
                    base_rom_path=rom_info["path"],
                )
            patch_path_str = str(patch_path)

        compiled_scs: list[dict[str, Any]] = []
        for idx, sc in enumerate(raw_scenarios):
            sname = _sanitize_slug(sc.get("name") or sc.get("case_id") or f"scenario_{idx + 1}")
            p1_seq = compile_input_macro(
                sc.get("p1_input_sequence") if sc.get("p1_input_sequence") is not None else sc.get("p1_input"),
                facing_left=False,
            )
            p2_seq = compile_input_macro(
                sc.get("p2_input_sequence") if sc.get("p2_input_sequence") is not None else sc.get("p2_input"),
                facing_left=True,
            )
            compiled_scs.append({
                "case_id": str(sc.get("case_id") or sname),
                "name": sname,
                "dist": max(36, min(260, int(sc.get("distance", 160)))),
                "p1_hp": max(1, min(223, int(sc.get("p1_hp", 223)))),
                "p1_sp": max(0, min(223, int(sc.get("p1_sp", 223)))),
                "p2_hp": max(1, min(223, int(sc.get("p2_hp", 223)))),
                "p2_sp": max(0, min(223, int(sc.get("p2_sp", 223)))),
                "obs": max(20, min(480, int(sc.get("observe_frames", 95)))),
                "p1_delay": max(0, min(180, int(sc.get("p1_delay", 0)))),
                "p2_delay": max(0, min(180, int(sc.get("p2_delay", 0)))),
                "trig_dist": int(sc["p1_trigger_on_p2_proj_dist"]) if sc.get("p1_trigger_on_p2_proj_dist") is not None else -1,
                "hold_back_after_p1": bool(sc.get("hold_back_after_p1", False)),
                "prerequisite": str(sc.get("prerequisite") or ""),
                "setup_absorb_dragon": bool(sc.get("setup_absorb_dragon", sc.get("kind") == "conditional_phase2_super")),
                "capture_frame_burst": int(sc.get("capture_frame_burst", 0)),
                "p1_seq": p1_seq,
                "p2_seq": p2_seq,
            })

        job_path = stage_dir / "native_job.json"
        out_path = stage_dir / "native_out.json"
        job_path.write_text(
            json.dumps(
                {
                    "official_rom_path": str(rom_info["path"]),
                    "patch_path": patch_path_str,
                    "p1_rom_idx": p1_rom_idx,
                    "p2_rom_idx": p2_rom_idx,
                    "stage_id": int(stage_id),
                    "shot_dir": str(shot_root),
                    "scenarios": compiled_scs,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        env = os.environ.copy()
        env["PYTHONPATH"] = str(REPO_DIR) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        run_kw: dict[str, Any] = {}
        if os.name == "nt":
            run_kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        proc = subprocess.run(
            [sys.executable, "-m", "character_studio.native_runner", "--job", str(job_path), "--out", str(out_path)],
            cwd=str(REPO_DIR),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            **run_kw,
        )
        if proc.returncode != 0 or not out_path.is_file():
            raise RuntimeError(
                f"原生 Libretro 场景验证失败 (rc={proc.returncode}): {(proc.stderr or proc.stdout)[-500:]}"
            )
        res = json.loads(out_path.read_text(encoding="utf-8"))
        res["project_id"] = pid
        res["opponent_mod_id"] = opponent_mod_id or ""
        res["official_rom_crc32"] = rom_info["crc32"]
        res["zero_rom_modified_on_disk"] = True
        res["screenshot_dir"] = str(shot_root)
        res["patch_bytes"] = patch_rep.get("patch_bytes")
        return res


def _main() -> int:
    import argparse

    ap = argparse.ArgumentParser(description="Isolated Pure-RAM Native Libretro Scenario Worker")
    ap.add_argument("--job", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    job = json.loads(Path(args.job).read_text(encoding="utf-8"))
    res = _run_worker_job(job)
    Path(args.out).write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
