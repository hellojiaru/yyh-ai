# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Real-time 60fps Human vs AI / 2v2 Co-op / 1v3 Takeover Launcher & AI Server.

Launches BizHawk (Genesis Plus GX, 6-button controller, full Sega MD audio, keyboard + gamepad)
and runs our trained 1v1 / 1v3 neural fighter models live on CPU at <2.5ms per 4-frame step.
"""
from __future__ import annotations

import argparse
from array import array
import base64
from collections import Counter, deque
from dataclasses import dataclass
import gzip
import hashlib
import io
import json
import os
import random
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
import zipfile
import zlib
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]

# Fast-path pure-DLL HD-2D client runner (hosted inside official signed pythonw.exe — zero custom .exe!)
if len(sys.argv) >= 3 and sys.argv[1] == "--run-hd-cfg":
    import ctypes as _ct
    if sys.platform == "win32":
        try:
            _ct.windll.shell32.SetCurrentProcessExplicitAppUserModelID("YYH.AI.BattleLauncher.HD2D")
        except Exception:
            pass
    _hd_dll = ROOT / "hd_client" / "bin" / "yyh_hd.dll"
    if sys.platform == "win32" and hasattr(os, "add_dll_directory"):
        os.add_dll_directory(str(_hd_dll.parent))
    _lib = _ct.CDLL(str(_hd_dll))
    _lib.yyh_hd_run_ai_cfg.argtypes = [_ct.c_char_p]
    _lib.yyh_hd_run_ai_cfg.restype = _ct.c_int
    sys.exit(int(_lib.yyh_hd_run_ai_cfg(sys.argv[2].encode("utf-8"))))

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from multiplayer_config import (
    BRAIN_CATALOG,
    BRAIN_DESC_PILL,
    BRAIN_INFO,
    DEVICE_KEYS,
    KB2_PRESET_NUMPAD,
    MATCH_MODES,
    MODE_ACTIVE_SLOTS,
    MODE_DEFAULT_TEAMS,
    QUICK_SCENARIOS,
    TEAM_META,
    MultiGamepadPoller,
    SeatConfig,
    brain_label,
    brain_supports_style,
    compute_rom_difficulty,
    default_seats_for_mode,
    device_label,
    find_kb_collisions,
    open_controller_hub_dialog,
    resolve_seat_devices,
)
from multi_ai_runtime import MultiSeatAIRuntime, seat_to_pad_port
from launcher_help import open_advanced_settings_dialog, open_help_guide_dialog

LAUNCHER_VERSION = "3.0.2"
LAUNCHER_BUILD_DATE = "2026-12-08"
ENABLE_ONLINE_UPDATER = True

# Ensure bundled portable Windows runtime finds local Tcl/Tk libraries cleanly on any PC
_BUNDLED_TCL = ROOT / "runtime" / "tcl"
if (_BUNDLED_TCL / "tcl8.6").is_dir():
    os.environ.setdefault("TCL_LIBRARY", str(_BUNDLED_TCL / "tcl8.6"))
if (_BUNDLED_TCL / "tk8.6").is_dir():
    os.environ.setdefault("TK_LIBRARY", str(_BUNDLED_TCL / "tk8.6"))

# Heavy AI modules are lazy-loaded in a background thread so
# the launcher window opens in <150ms!
# Release builds use zero-PyTorch ONNX Runtime (core/yyh_infer.py + models/*.onnx);
# local dev checkouts seamlessly fall back to PyTorch + yyh.v2.*.
np: Any = None
torch: Any = None
OnnxFighterModel: Any = None
ACTOR_HIDDEN: int = 384
MAX_HP: int = 223
ACTION_COUNT: int = 49
ACTION_NAMES: tuple[str, ...] = ()
BASE_ACTIONS: Any = None
STEP_FRAMES: int = 4
V2_SKILLS: Any = None
action_pads: Any = None
THROW_SIGNATURE: Any = None
CROWD_HIDDEN: int = 256
CrowdNetV4: Any = None
StandaloneCrowdNetV5: Any = None
V5_HIDDEN: int = 384
CROWD_GLOBAL_DIM: int = 0
FOE_CAT_DIM: int = 0
FOE_FEAT_DIM: int = 0
HOSTILE_OBJ_FEAT_DIM: int = 0
MAX_FOES: int = 3
MAX_HOSTILE_OBJS: int = 9
OWN_STATUS_DIM: int = 0
encode_crowd_features: Any = None
encode_own_status: Any = None
select_ordered_foes: Any = None
FighterNetV2: Any = None
TOTAL_HIDDEN: int = 640
CAT_COUNT: int = 8
DIZZY_MOTION: int = 0x2B
FRAME_SCALAR_DIM: int = 108
HIEI_BUFF_PTR_VAL: int = 0x5946
HIEI_ROLE_ID: int = 22
HITSTUN_MOTIONS: frozenset[int] = frozenset((0x20, 0x21, 0x25, 0x28))
OBJ_CAT_COUNT: int = 6
OBS_SCALAR_DIM: int = 432
STACK_FRAMES: int = 4
encode_frame: Any = None
GUARD_ACTION_IDS: frozenset[int] = frozenset()
PASSIVE_FAR_ACTION_IDS: tuple[int, ...] = ()
apply_human_rules_mask: Any = None
sustain_action_for_hold: Any = None
encode_mode_vec: Any = None
InRoundAdaptTracker: Any = None
Z_DASH_FWD_ACTION: int = 37
FA_THROW_ACTION: int = 13
HORIZ_MOVE_ACTIONS: frozenset[int] = frozenset()
FWD_DIR_ACTIONS: frozenset[int] = frozenset()
DOUBLE_TAP_DASH_WINDOW_FRAMES: int = 16
CROUCH_B_ACTIONS: frozenset[int] = frozenset()
DASH_B_BLOCKED_SET: frozenset[int] = frozenset()
DASH_B_LOCKOUT_FRAMES: int = 20
HUMAN_22_SETTLE_FRAMES: int = 12
LANE_TRAP_THROW_BLOCKED_SET: frozenset[int] = frozenset()
LANE_TRAP_THROW_LOCKOUT_FRAMES: int = 22
SKILL_IS_22_GROUND: Any = None
ROLE_TO_IDX: dict[int, int] = {}
GUARDSTUN_MOTION: int = 0x2C
DASH_FWD_MOTION: int = 0x0B
DASH_BACK_MOTION: int = 0x0C
WALK_MOTIONS: frozenset[int] = frozenset((0x03, 0x04))
THROW_TUMBLE_MOTIONS: frozenset[int] = frozenset((0x26, 0x2F, 0x30))
TIME_FREEZE_ROUTINE: int = 0x15094
CHARGE_ACTION_ID: int = 40


def _live_dizzy_mash_pad(frame_idx: int, decision_freq: int = 4) -> int:
    """ROM-verified human-speed dizzy-shake input (0x01A28E: rising edge on $72 cuts 16-bit $84 by -3/frame).
    Bit layout matches yyh.native.buttons: left=64|a=2 -> 66, right=128|b=1 -> 129.
    """
    if decision_freq <= 4:
        return 66 if (frame_idx & 1) == 0 else 129
    if decision_freq <= 8:
        m = frame_idx % 3
        return 66 if m == 0 else (129 if m == 1 else 0)
    if decision_freq <= 12:
        m = frame_idx % 5
        return 66 if m == 0 else (129 if m == 2 else 0)
    m = frame_idx % 8
    return 66 if m == 0 else (129 if m == 4 else 0)

_BACKEND_LOCK = threading.Lock()
_BACKEND_LOADED = False
_BACKEND_ERROR: str | None = None


def _console(msg: str) -> None:
    try:
        print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)
    except Exception:
        pass


def ensure_ai_backend() -> None:
    """Thread-safe lazy import of zero-PyTorch ONNX core (release) or PyTorch yyh.v2.* (dev)."""
    global _BACKEND_LOADED, _BACKEND_ERROR
    global np, torch, OnnxFighterModel, ACTOR_HIDDEN
    global MAX_HP, ACTION_COUNT, ACTION_NAMES, BASE_ACTIONS, STEP_FRAMES, V2_SKILLS, action_pads
    global THROW_SIGNATURE, CROWD_HIDDEN, CrowdNetV4, StandaloneCrowdNetV5, V5_HIDDEN
    global CROWD_GLOBAL_DIM, FOE_CAT_DIM, FOE_FEAT_DIM, HOSTILE_OBJ_FEAT_DIM, MAX_FOES, MAX_HOSTILE_OBJS
    global OWN_STATUS_DIM, encode_crowd_features, encode_own_status, select_ordered_foes
    global FighterNetV2, TOTAL_HIDDEN, CAT_COUNT, DIZZY_MOTION, FRAME_SCALAR_DIM
    global HIEI_BUFF_PTR_VAL, HIEI_ROLE_ID, HITSTUN_MOTIONS, OBJ_CAT_COUNT, OBS_SCALAR_DIM, STACK_FRAMES
    global encode_frame, GUARD_ACTION_IDS, PASSIVE_FAR_ACTION_IDS
    global apply_human_rules_mask, sustain_action_for_hold, encode_mode_vec, InRoundAdaptTracker
    global Z_DASH_FWD_ACTION, FA_THROW_ACTION, HORIZ_MOVE_ACTIONS, FWD_DIR_ACTIONS, DOUBLE_TAP_DASH_WINDOW_FRAMES, CROUCH_B_ACTIONS, DASH_B_BLOCKED_SET
    global DASH_B_LOCKOUT_FRAMES, HUMAN_22_SETTLE_FRAMES, LANE_TRAP_THROW_BLOCKED_SET, LANE_TRAP_THROW_LOCKOUT_FRAMES
    global SKILL_IS_22_GROUND, ROLE_TO_IDX, TIME_FREEZE_ROUTINE

    if _BACKEND_LOADED:
        return
    with _BACKEND_LOCK:
        if _BACKEND_LOADED:
            return
        t0 = time.perf_counter()
        use_onnx_core = (ROOT / "core" / "yyh_infer.py").exists()
        _console("[AI引擎] 正在初始化本地推理引擎...")
        try:
            import numpy as _np
            np = _np

            if use_onnx_core:
                core_dir = str(ROOT / "core")
                if core_dir not in sys.path:
                    sys.path.insert(0, core_dir)
                import yyh_infer as yi

                OnnxFighterModel = yi.OnnxFighterModel
                ACTOR_HIDDEN = yi.ACTOR_HIDDEN
                MAX_HP = yi.MAX_HP
                ACTION_COUNT = yi.ACTION_COUNT
                ACTION_NAMES = yi.ACTION_NAMES
                BASE_ACTIONS = yi.BASE_ACTIONS
                STEP_FRAMES = yi.STEP_FRAMES
                action_pads = yi.action_pads
                THROW_SIGNATURE = yi.THROW_SIGNATURE
                V5_HIDDEN = yi.V5_HIDDEN
                CROWD_GLOBAL_DIM = yi.CROWD_GLOBAL_DIM
                FOE_CAT_DIM = yi.FOE_CAT_DIM
                FOE_FEAT_DIM = yi.FOE_FEAT_DIM
                HOSTILE_OBJ_FEAT_DIM = yi.HOSTILE_OBJ_FEAT_DIM
                MAX_FOES = yi.MAX_FOES
                MAX_HOSTILE_OBJS = yi.MAX_HOSTILE_OBJS
                OWN_STATUS_DIM = yi.OWN_STATUS_DIM
                encode_crowd_features = yi.encode_crowd_features
                encode_own_status = yi.encode_own_status
                select_ordered_foes = yi.select_ordered_foes
                CAT_COUNT = yi.CAT_COUNT
                DIZZY_MOTION = yi.DIZZY_MOTION
                FRAME_SCALAR_DIM = yi.FRAME_SCALAR_DIM
                HIEI_BUFF_PTR_VAL = yi.HIEI_BUFF_PTR_VAL
                HIEI_ROLE_ID = yi.HIEI_ROLE_ID
                HITSTUN_MOTIONS = yi.HITSTUN_MOTIONS
                OBJ_CAT_COUNT = yi.OBJ_CAT_COUNT
                OBS_SCALAR_DIM = yi.OBS_SCALAR_DIM
                STACK_FRAMES = yi.STACK_FRAMES
                encode_frame = yi.encode_frame
                GUARD_ACTION_IDS = yi.GUARD_ACTION_IDS
                PASSIVE_FAR_ACTION_IDS = tuple(
                    i for i, name in enumerate(ACTION_NAMES[:36])
                    if name in ("N", "D", "B", "DB") or "+C" in name
                )
                apply_human_rules_mask = getattr(yi, "apply_human_rules_mask", None)
                sustain_action_for_hold = getattr(yi, "sustain_action_for_hold", None)
                encode_mode_vec = getattr(yi, "encode_mode_vec", None)
                InRoundAdaptTracker = getattr(yi, "InRoundAdaptTracker", None)
                Z_DASH_FWD_ACTION = int(getattr(yi, "Z_DASH_FWD_ACTION", 37))
                FA_THROW_ACTION = int(getattr(yi, "FA_THROW_ACTION_IDX", ACTION_NAMES.index("F+A")))
                HORIZ_MOVE_ACTIONS = getattr(yi, "HORIZ_MOVE_ACTIONS", frozenset({37, 12, 28, 38}))
                FWD_DIR_ACTIONS = getattr(yi, "FWD_DIR_ACTIONS", frozenset({8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19}))
                DOUBLE_TAP_DASH_WINDOW_FRAMES = int(getattr(yi, "DOUBLE_TAP_DASH_WINDOW_FRAMES", 16))
                CROUCH_B_ACTIONS = getattr(yi, "CROUCH_B_ACTIONS", frozenset({18, 26, 22}))
                DASH_B_BLOCKED_SET = getattr(yi, "DASH_B_BLOCKED_SET", frozenset())
                DASH_B_LOCKOUT_FRAMES = int(getattr(yi, "DASH_B_LOCKOUT_FRAMES", 20))
                HUMAN_22_SETTLE_FRAMES = int(getattr(yi, "HUMAN_22_SETTLE_FRAMES", 12))
                LANE_TRAP_THROW_BLOCKED_SET = getattr(yi, "LANE_TRAP_THROW_BLOCKED_SET", frozenset())
                LANE_TRAP_THROW_LOCKOUT_FRAMES = int(getattr(yi, "LANE_TRAP_THROW_LOCKOUT_FRAMES", 22))
                SKILL_IS_22_GROUND = getattr(yi, "SKILL_IS_22_GROUND", None)
                ROLE_TO_IDX = getattr(yi, "ROLE_TO_IDX", {})
                TIME_FREEZE_ROUTINE = int(getattr(yi, "TIME_FREEZE_ROUTINE", 0x15094))
                _BACKEND_LOADED = True
                _BACKEND_ERROR = None
                _console(f"[AI引擎] ONNX 极速推理引擎初始化完成（耗时 {time.perf_counter() - t0:.2f} 秒），随时可以开战！")
                return

            import torch as _torch
            from yyh.native import MAX_HP as _MAX_HP
            from yyh.v2.actions import (
                ACTION_COUNT as _ACTION_COUNT,
                ACTION_NAMES as _ACTION_NAMES,
                BASE_ACTIONS as _BASE_ACTIONS,
                CROUCH_B_ACTIONS as _CROUCH_B_ACTIONS,
                DASH_B_BLOCKED_SET as _DASH_B_BLOCKED_SET,
                DASH_B_LOCKOUT_FRAMES as _DASH_B_LOCKOUT_FRAMES,
                DOUBLE_TAP_DASH_WINDOW_FRAMES as _DOUBLE_TAP_DASH_WINDOW_FRAMES,
                FWD_DIR_ACTIONS as _FWD_DIR_ACTIONS,
                HORIZ_MOVE_ACTIONS as _HORIZ_MOVE_ACTIONS,
                HUMAN_22_SETTLE_FRAMES as _HUMAN_22_SETTLE_FRAMES,
                LANE_TRAP_THROW_BLOCKED_SET as _LANE_TRAP_THROW_BLOCKED_SET,
                LANE_TRAP_THROW_LOCKOUT_FRAMES as _LANE_TRAP_THROW_LOCKOUT_FRAMES,
                ROLE_TO_IDX as _ROLE_TO_IDX,
                SKILL_IS_22_GROUND as _SKILL_IS_22_GROUND,
                STEP_FRAMES as _STEP_FRAMES,
                V2_SKILLS as _V2_SKILLS,
                Z_DASH_FWD_ACTION as _Z_DASH_FWD_ACTION,
                action_pads as _action_pads,
                apply_human_rules_mask as _apply_human_rules_mask,
                sustain_action_for_hold as _sustain_action_for_hold,
            )
            from yyh.v2.crowd_arena import THROW_SIGNATURE as _THROW_SIGNATURE
            from yyh.v2.crowd_model import CROWD_HIDDEN as _CROWD_HIDDEN, CrowdNetV4 as _CrowdNetV4
            from yyh.v2.crowd_v5_model import StandaloneCrowdNetV5 as _StandaloneCrowdNetV5, V5_HIDDEN as _V5_HIDDEN
            from yyh.v2.crowd_obs import (
                CROWD_GLOBAL_DIM as _CROWD_GLOBAL_DIM,
                FOE_CAT_DIM as _FOE_CAT_DIM,
                FOE_FEAT_DIM as _FOE_FEAT_DIM,
                HOSTILE_OBJ_FEAT_DIM as _HOSTILE_OBJ_FEAT_DIM,
                MAX_FOES as _MAX_FOES,
                MAX_HOSTILE_OBJS as _MAX_HOSTILE_OBJS,
                OWN_STATUS_DIM as _OWN_STATUS_DIM,
                encode_crowd_features as _encode_crowd_features,
                encode_own_status as _encode_own_status,
                select_ordered_foes as _select_ordered_foes,
            )
            from yyh.v2.adapt import InRoundAdaptTracker as _InRoundAdaptTracker
            from yyh.v2.model import (
                FighterNetV2 as _FighterNetV2,
                TOTAL_HIDDEN as _TOTAL_HIDDEN,
                encode_mode_vec as _encode_mode_vec,
            )
            from yyh.v2.obs import (
                CAT_COUNT as _CAT_COUNT,
                DIZZY_MOTION as _DIZZY_MOTION,
                FRAME_SCALAR_DIM as _FRAME_SCALAR_DIM,
                HIEI_BUFF_PTR_VAL as _HIEI_BUFF_PTR_VAL,
                HIEI_ROLE_ID as _HIEI_ROLE_ID,
                HITSTUN_MOTIONS as _HITSTUN_MOTIONS,
                OBJ_CAT_COUNT as _OBJ_CAT_COUNT,
                OBS_SCALAR_DIM as _OBS_SCALAR_DIM,
                STACK_FRAMES as _STACK_FRAMES,
                TIME_FREEZE_ROUTINE as _TIME_FREEZE_ROUTINE,
                encode_frame as _encode_frame,
            )

            torch = _torch
            MAX_HP = _MAX_HP
            ACTION_COUNT = _ACTION_COUNT
            ACTION_NAMES = _ACTION_NAMES
            BASE_ACTIONS = _BASE_ACTIONS
            STEP_FRAMES = _STEP_FRAMES
            V2_SKILLS = _V2_SKILLS
            action_pads = _action_pads
            THROW_SIGNATURE = _THROW_SIGNATURE
            CROWD_HIDDEN = _CROWD_HIDDEN
            CrowdNetV4 = _CrowdNetV4
            StandaloneCrowdNetV5 = _StandaloneCrowdNetV5
            V5_HIDDEN = _V5_HIDDEN
            CROWD_GLOBAL_DIM = _CROWD_GLOBAL_DIM
            FOE_CAT_DIM = _FOE_CAT_DIM
            FOE_FEAT_DIM = _FOE_FEAT_DIM
            HOSTILE_OBJ_FEAT_DIM = _HOSTILE_OBJ_FEAT_DIM
            MAX_FOES = _MAX_FOES
            MAX_HOSTILE_OBJS = _MAX_HOSTILE_OBJS
            OWN_STATUS_DIM = _OWN_STATUS_DIM
            encode_crowd_features = _encode_crowd_features
            encode_own_status = _encode_own_status
            select_ordered_foes = _select_ordered_foes
            FighterNetV2 = _FighterNetV2
            TOTAL_HIDDEN = _TOTAL_HIDDEN
            CAT_COUNT = _CAT_COUNT
            DIZZY_MOTION = _DIZZY_MOTION
            FRAME_SCALAR_DIM = _FRAME_SCALAR_DIM
            HIEI_BUFF_PTR_VAL = _HIEI_BUFF_PTR_VAL
            HIEI_ROLE_ID = _HIEI_ROLE_ID
            HITSTUN_MOTIONS = _HITSTUN_MOTIONS
            OBJ_CAT_COUNT = _OBJ_CAT_COUNT
            OBS_SCALAR_DIM = _OBS_SCALAR_DIM
            STACK_FRAMES = _STACK_FRAMES
            encode_frame = _encode_frame
            GUARD_ACTION_IDS = frozenset(i for i, name in enumerate(ACTION_NAMES) if "+C" in name)
            PASSIVE_FAR_ACTION_IDS = tuple(
                i for i, name in enumerate(ACTION_NAMES[:36])
                if name in ("N", "D", "B", "DB") or "+C" in name
            )
            apply_human_rules_mask = _apply_human_rules_mask
            sustain_action_for_hold = _sustain_action_for_hold
            encode_mode_vec = _encode_mode_vec
            InRoundAdaptTracker = _InRoundAdaptTracker
            Z_DASH_FWD_ACTION = _Z_DASH_FWD_ACTION
            FA_THROW_ACTION = ACTION_NAMES.index("F+A")
            HORIZ_MOVE_ACTIONS = _HORIZ_MOVE_ACTIONS
            FWD_DIR_ACTIONS = _FWD_DIR_ACTIONS
            DOUBLE_TAP_DASH_WINDOW_FRAMES = _DOUBLE_TAP_DASH_WINDOW_FRAMES
            CROUCH_B_ACTIONS = _CROUCH_B_ACTIONS
            DASH_B_BLOCKED_SET = _DASH_B_BLOCKED_SET
            DASH_B_LOCKOUT_FRAMES = _DASH_B_LOCKOUT_FRAMES
            HUMAN_22_SETTLE_FRAMES = _HUMAN_22_SETTLE_FRAMES
            LANE_TRAP_THROW_BLOCKED_SET = _LANE_TRAP_THROW_BLOCKED_SET
            LANE_TRAP_THROW_LOCKOUT_FRAMES = _LANE_TRAP_THROW_LOCKOUT_FRAMES
            SKILL_IS_22_GROUND = _SKILL_IS_22_GROUND
            ROLE_TO_IDX = _ROLE_TO_IDX
            TIME_FREEZE_ROUTINE = _TIME_FREEZE_ROUTINE
            _BACKEND_LOADED = True
            _BACKEND_ERROR = None
            _console(f"[AI引擎] 推理引擎初始化完成（耗时 {time.perf_counter() - t0:.2f} 秒），随时可以开战！")
        except Exception as exc:
            _BACKEND_ERROR = f"{type(exc).__name__}: {exc}"
            _console(f"[错误] AI 推理引擎初始化失败：{_BACKEND_ERROR}")
            raise

EMULATOR = ROOT / "emulator" / "EmuHawk.exe"
HD_CLIENT_DLL = ROOT / "hd_client" / "bin" / "yyh_hd.dll"
HD_CLIENT_EXE = ROOT / "hd_client" / "bin" / "yyh_hd.exe"
HD_STATES_DIR = ROOT / "hd_client" / "states"
HD_PACKS_DIR = ROOT / "hd_packs"
APP_ICON_ICO = ROOT / "hd_client" / "assets" / "yyh_icon.ico"
APP_ICON_PNG = ROOT / "hd_client" / "assets" / "yyh_icon.png"


def _has_hd_client() -> bool:
    return HD_CLIENT_DLL.exists() or HD_CLIENT_EXE.exists()


def _sanitize_pack_id(raw: str) -> str:
    cleaned = "".join(ch if (ch.isalnum() or ch in "._-") else "_" for ch in str(raw or "").strip())
    cleaned = cleaned.strip("._-")
    return cleaned[:64] or "hd_pack"


def _inspect_hd_pack_dir(pack_dir: Path) -> dict[str, Any] | None:
    if not pack_dir.is_dir():
        return None
    meta: dict[str, Any] = {}
    meta_path = pack_dir / "pack.json"
    if meta_path.is_file():
        try:
            loaded = json.loads(meta_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                meta = loaded
        except Exception:
            meta = {}

    stages_dir = pack_dir / "stages"
    portraits_dir = pack_dir / "portraits"
    fighters_dir = pack_dir / "fighters"
    custom_fighters_dir = pack_dir / "custom_fighters"

    stages_cnt = 0
    if stages_dir.is_dir():
        for st_id in (0, 2, 4, 6, 8, 10, 12, 14):
            if (stages_dir / f"stage_{st_id:02d}_plane_a.png").is_file() or (
                stages_dir / f"stage_{st_id:02d}_plane_b.png"
            ).is_file():
                stages_cnt += 1

    portraits_cnt = 0
    if portraits_dir.is_dir():
        for cid in range(1, 12):
            if (portraits_dir / f"portrait_{cid:02d}.png").is_file():
                portraits_cnt += 1

    l4_fighters_cnt = 0
    if fighters_dir.is_dir():
        for mf in fighters_dir.glob("*_l4_meta.bin"):
            if mf.is_file():
                l4_fighters_cnt += 1

    custom_fighter_ids: list[str] = []
    if custom_fighters_dir.is_dir():
        for sub in sorted(custom_fighters_dir.iterdir(), key=lambda p: p.name.lower()):
            if not sub.is_dir():
                continue
            if (sub / "l4_meta.bin").is_file() or (sub / "portrait.png").is_file() or any(sub.glob("*_l4_meta.bin")):
                custom_fighter_ids.append(sub.name)
    custom_fighters_cnt = len(custom_fighter_ids)

    if stages_cnt == 0 and portraits_cnt == 0 and l4_fighters_cnt == 0 and custom_fighters_cnt == 0:
        return None

    total_bytes = 0
    try:
        for f in pack_dir.rglob("*"):
            if f.is_file():
                total_bytes += f.stat().st_size
    except Exception:
        pass

    try:
        priority = int(meta.get("priority", 100))
    except Exception:
        priority = 100

    pack_id = pack_dir.name
    raw_name = str(meta.get("name") or pack_id)
    name_zh = str(meta.get("name_zh") or raw_name)
    name_en = str(meta.get("name_en") or raw_name)
    raw_desc = str(meta.get("description") or "")
    desc_zh = str(meta.get("description_zh") or raw_desc)
    desc_en = str(meta.get("description_en") or raw_desc)
    return {
        "id": pack_id,
        "path": pack_dir.resolve(),
        "name": name_zh,
        "name_en": name_en,
        "version": str(meta.get("version") or "1.0"),
        "author": str(meta.get("author") or ""),
        "description": desc_zh,
        "description_en": desc_en,
        "priority": priority,
        "stages_cnt": stages_cnt,
        "portraits_cnt": portraits_cnt,
        "l4_fighters_cnt": l4_fighters_cnt,
        "custom_fighters_cnt": custom_fighters_cnt,
        "custom_fighter_ids": custom_fighter_ids,
        "size_mb": round(total_bytes / (1024.0 * 1024.0), 2),
    }


def scan_hd_packs(packs_root: Path | None = None) -> list[dict[str, Any]]:
    """Scan installed external HD Mod Packs under hd_packs/ (sorted highest priority first)."""
    base = packs_root if packs_root is not None else HD_PACKS_DIR
    if not base.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for child in sorted(base.iterdir(), key=lambda p: p.name.lower()):
        if not child.is_dir() or child.name.startswith((".", "_")):
            continue
        info = _inspect_hd_pack_dir(child)
        if info is not None:
            out.append(info)
    out.sort(key=lambda item: (-int(item.get("priority", 100)), str(item.get("id", "")).lower()))
    return out


def resolve_enabled_hd_pack_dirs(
    enabled_ids: list[str] | None = None,
    *,
    settings: dict[str, Any] | None = None,
    packs_root: Path | None = None,
    order_ids: list[str] | None = None,
) -> list[Path]:
    """Return ordered absolute directories of enabled external HD Mod Packs (respecting user priority order)."""
    cfg = settings if settings is not None else load_user_settings()
    if enabled_ids is None:
        raw = cfg.get("enabled_hd_packs")
        enabled_ids = [str(x) for x in raw] if isinstance(raw, list) else []
    if order_ids is None:
        raw_ord = cfg.get("hd_pack_order")
        order_ids = [str(x) for x in raw_ord] if isinstance(raw_ord, list) else []
    enabled_set = {str(x) for x in enabled_ids if str(x).strip()}
    if not enabled_set:
        return []
    packs = [p for p in scan_hd_packs(packs_root) if p["id"] in enabled_set]
    if order_ids:
        rank = {pid: i for i, pid in enumerate(order_ids)}
        packs.sort(key=lambda p: (rank.get(p["id"], 9999), -int(p.get("priority", 100)), str(p.get("id", "")).lower()))
    return [p["path"] for p in packs]


def _get_mod_subs_mod() -> Any:
    """Lazy-load scripts/mod_subscriptions.py cleanly in both dev and portable release builds."""
    scripts_dir = str(Path(__file__).resolve().parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import mod_subscriptions  # type: ignore[import-not-found]
    return mod_subscriptions


def _get_updater_mod() -> Any:
    """Lazy-load scripts/updater.py cleanly when online updater is enabled and bundled."""
    if not ENABLE_ONLINE_UPDATER:
        return None
    scripts_dir = str(Path(__file__).resolve().parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import updater  # type: ignore[import-not-found]
    except ImportError:
        return None
    return updater


def import_hd_pack_zip(zip_path: Path, *, packs_root: Path | None = None, lang: str = "zh") -> dict[str, Any]:
    """Safely validate & extract an external HD Mod Pack (.zip / .yyhpack) into hd_packs/<pack_id>/."""
    base = packs_root if packs_root is not None else HD_PACKS_DIR
    zp = Path(zip_path)
    if not zp.is_file():
        raise ValueError(f"File not found: {zp}")

    ms = _get_mod_subs_mod()

    with zipfile.ZipFile(zp, "r") as zf:
        members = [m for m in zf.infolist() if m.filename and not m.filename.startswith("__MACOSX/")]
        if not members:
            raise ValueError("压缩包为空 / ZIP archive is empty.")

        norm_parts: list[tuple[zipfile.ZipInfo, list[str]]] = []
        for m in members:
            raw_name = m.filename.replace("\\", "/")
            if raw_name.startswith("/") or (len(raw_name) >= 2 and raw_name[1] == ":"):
                raise ValueError(f"Unsafe archive path: {m.filename}")
            parts = [seg for seg in raw_name.split("/") if seg and seg != "."]
            if any(seg == ".." for seg in parts):
                raise ValueError(f"Unsafe archive path traversal: {m.filename}")
            if not m.is_dir() and parts:
                fname_low = parts[-1].lower()
                ext = Path(fname_low).suffix.lower()
                if ext in ms.FORBIDDEN_EXTS:
                    raise ValueError(f"安全拦截：禁止包含可执行程序或脚本 ({m.filename})")
                if ext in ms.ROM_FORBIDDEN_EXTS or (ext == ".md" and fname_low != "readme.md"):
                    raise ValueError(f"合规拦截：扩展包中严禁包含 ROM 镜像 ({m.filename})")
                if ext == ".bin" and m.file_size >= 512:
                    with zf.open(m, "r") as bf:
                        hdr = bf.read(512)
                    if b"SEGA MEGA DRIVE" in hdr or b"SEGA GENESIS" in hdr:
                        raise ValueError(f"合规拦截：检测到疑似 MD ROM 镜像 ({m.filename})")
            if parts:
                norm_parts.append((m, parts))

        # Detect optional single top-level wrapper folder inside ZIP
        known_roots = {"pack.json", "stages", "portraits", "fighters", "custom_fighters"}
        top_names = {parts[0] for _, parts in norm_parts}
        strip_prefix = ""
        if len(top_names) == 1:
            only_top = next(iter(top_names))
            if only_top.lower() not in known_roots:
                second_names = {parts[1].lower() for _, parts in norm_parts if len(parts) >= 2}
                if second_names & known_roots:
                    strip_prefix = only_top

        # Check pack.json id if present
        pack_id = _sanitize_pack_id(zp.stem)
        for m, parts in norm_parts:
            rel = parts[1:] if strip_prefix else parts
            if len(rel) == 1 and rel[0].lower() == "pack.json" and not m.is_dir():
                try:
                    meta = json.loads(zf.read(m).decode("utf-8"))
                    if isinstance(meta, dict) and meta.get("id"):
                        pack_id = _sanitize_pack_id(str(meta["id"]))
                except Exception:
                    pass
                break

        base.mkdir(parents=True, exist_ok=True)
        stage_dir = base / f"._importing_{pack_id}_{int(time.time() * 1000)}"
        stage_dir.mkdir(parents=True, exist_ok=True)
        try:
            stage_root_res = stage_dir.resolve()
            for m, parts in norm_parts:
                rel = parts[1:] if strip_prefix else parts
                if not rel:
                    continue
                target = (stage_dir / Path(*rel)).resolve()
                try:
                    target.relative_to(stage_root_res)
                except ValueError as exc:
                    raise ValueError(f"Unsafe archive target: {m.filename}") from exc
                if m.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(m, "r") as src_f, target.open("wb") as dst_f:
                        shutil.copyfileobj(src_f, dst_f)

            info = _inspect_hd_pack_dir(stage_dir)
            if info is None:
                if lang == "en":
                    raise ValueError(
                        "No valid HD Mod Pack assets found in ZIP.\n"
                        "Expected stages/stage_XX_plane_a.png, portraits/portrait_CC.png, or fighters/*_l4_meta.bin."
                    )
                raise ValueError(
                    "压缩包中未检测到有效的高清扩展包内容。\n"
                    "需要包含 stages/（舞台）、portraits/（头像）或 fighters/*_l4_meta.bin（L4 角色）。"
                )

            final_dir = base / pack_id
            if final_dir.exists():
                shutil.rmtree(final_dir)
            stage_dir.rename(final_dir)
            final_info = _inspect_hd_pack_dir(final_dir)
            assert final_info is not None
            return final_info
        except Exception:
            shutil.rmtree(stage_dir, ignore_errors=True)
            raise


def remove_hd_pack(pack_id: str, *, packs_root: Path | None = None) -> bool:
    base = (packs_root if packs_root is not None else HD_PACKS_DIR).resolve()
    target = (base / pack_id).resolve()
    try:
        target.relative_to(base)
    except ValueError:
        return False
    if target.is_dir() and target != base:
        shutil.rmtree(target)
        return True
    return False


# ---- Character Mod Packages (.yyhchar -> 100% In-RAM Runtime Soft-Patch) ----
CHAR_MODS_DIR = ROOT / "char_mods"
_CHAR_MOD_FORBIDDEN_EXTS: frozenset[str] = frozenset({
    ".exe", ".dll", ".bat", ".cmd", ".ps1", ".vbs", ".js", ".msi", ".scr", ".com", ".sh", ".py", ".pyd", ".so",
})
_CHAR_MOD_ROM_EXTS: frozenset[str] = frozenset({".gen", ".smd", ".rom"})


def _sanitize_char_mod_id(raw: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_\-]+", "_", (raw or "").strip().lower()).strip("_")
    return slug[:32] or f"char_{int(time.time()) % 100000}"


def scan_char_mods_launcher(mods_root: Path | None = None) -> list[dict[str, Any]]:
    """Pure-stdlib scan of installed copyright-free `.yyhchar` Character Mods under `char_mods/`.
    Works identically even in minimal portable builds without Pillow (`PIL`) or `character_studio`.
    """
    base = mods_root if mods_root is not None else CHAR_MODS_DIR
    if not base.exists():
        return []
    out: list[dict[str, Any]] = []
    for zp in sorted(base.glob("*.yyhchar")):
        if not zp.is_file():
            continue
        try:
            with zipfile.ZipFile(zp, "r") as zf:
                names = zf.namelist()
                if "character.json" not in names:
                    continue
                d = json.loads(zf.read("character.json").decode("utf-8"))
                prof = d.get("profile", {}) if isinstance(d, dict) else {}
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
                    "project_kind": d.get("project_kind", "original") if isinstance(d, dict) else "original",
                    "vanilla_slot": d.get("vanilla_slot") if isinstance(d, dict) else None,
                    "vanilla_skill_mode": d.get("vanilla_skill_mode") if isinstance(d, dict) else None,
                    "n_frames": n_frames,
                    "n_voices": n_voices,
                })
        except Exception:
            continue
    return out


def install_char_mod_bytes_launcher(
    zip_bytes: bytes,
    *,
    override_id: str | None = None,
    mods_root: Path | None = None,
) -> dict[str, Any]:
    """Pure-stdlib validation & installation of a `.yyhchar` Character Mod into `char_mods/`.
    Rejects Zip-Slip paths, copyrighted Mega Drive ROM files, and executable scripts.
    """
    base = mods_root if mods_root is not None else CHAR_MODS_DIR
    base.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        names = zf.namelist()
        if "character.json" not in names:
            raise ValueError("无效的 .yyhchar 角色 Mod：缺少 character.json")
        for info in zf.infolist():
            norm = info.filename.replace("\\", "/")
            parts = [p for p in norm.split("/") if p]
            if norm.startswith("/") or ".." in parts or (len(norm) >= 2 and norm[1] == ":"):
                raise ValueError(f"安全拦截：Mod 包内含非法路径穿越 ({info.filename})！")
            if info.is_dir():
                continue
            low = norm.lower()
            ext = Path(low).suffix
            fname = Path(low).name
            if ext in _CHAR_MOD_FORBIDDEN_EXTS:
                raise ValueError(f"安全拦截：Mod 包中禁止包含可执行/脚本文件 ({info.filename})！")
            if ext in _CHAR_MOD_ROM_EXTS or (ext == ".md" and fname != "readme.md"):
                raise ValueError(f"合规拦截：Mod 包中严禁包含 ROM 镜像文件 ({info.filename})！")
            if info.file_size >= 512 * 1024 and ext in (".bin", ".dat", ""):
                with zf.open(info, "r") as fh:
                    hdr = fh.read(0x200)
                if b"SEGA MEGA DRIVE" in hdr or b"SEGA GENESIS" in hdr or b"SEGA" in hdr[0x100:0x120]:
                    raise ValueError(f"合规拦截：检测到 Mega Drive ROM 文件头 ({info.filename})！")
        d = json.loads(zf.read("character.json").decode("utf-8"))
        prof = d.get("profile", {}) if isinstance(d, dict) else {}
        mod_id = _sanitize_char_mod_id(override_id or (d.get("id") if isinstance(d, dict) else "") or prof.get("name", "char_mod"))
        dst = base / f"{mod_id}.yyhchar"
        dst.write_bytes(zip_bytes)
        return {
            "ok": True,
            "id": mod_id,
            "path": str(dst.resolve()),
            "name": prof.get("name", mod_id),
            "size_kb": round(len(zip_bytes) / 1024.0, 1),
        }


def import_char_mod_file(src_path: Path, *, mods_root: Path | None = None) -> dict[str, Any]:
    """Validate (rejects any ROM files!) and install a `.yyhchar` Character Mod into `char_mods/`."""
    return install_char_mod_bytes_launcher(Path(src_path).read_bytes(), mods_root=mods_root or CHAR_MODS_DIR)


# ---- Stage Mod Packages (.yyhstage -> Zero-ROM Custom Arena & Terrain Gimmicks) ----
STAGE_MODS_DIR = ROOT / "stage_mods"


def _sanitize_stage_mod_id(raw: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "_", str(raw or "").strip()).strip("._-")
    return cleaned[:64] or "stage_mod"


def scan_stage_mods_launcher(mods_root: Path | None = None) -> list[dict[str, Any]]:
    """Pure-stdlib scan of installed copyright-free `.yyhstage` Stage Mods under `stage_mods/`."""
    base = mods_root if mods_root is not None else STAGE_MODS_DIR
    out: list[dict[str, Any]] = []
    if not base.is_dir():
        return out
    for fp in sorted(base.glob("*.yyhstage"), key=lambda p: p.name.lower()):
        try:
            with zipfile.ZipFile(fp, "r") as zf:
                names = set(zf.namelist())
                if "stage.json" not in names:
                    continue
                d = json.loads(zf.read("stage.json").decode("utf-8"))
                vis = d.get("visual") if isinstance(d.get("visual"), dict) else {}
                rul = d.get("rules") if isinstance(d.get("rules"), dict) else {}
                gims = [g for g in (d.get("gimmicks") or []) if isinstance(g, dict) and g.get("enabled", True)]
                sid = _sanitize_stage_mod_id(d.get("id") or fp.stem)
                bs = int(d.get("base_stage_id", 6))
                if bs not in (0, 2, 4, 6, 8, 10, 12, 14):
                    bs = 6
                out.append({
                    "id": sid,
                    "filename": fp.name,
                    "path": str(fp.resolve()),
                    "name": str(d.get("name") or sid),
                    "name_en": str(d.get("name_en") or d.get("name") or sid),
                    "version": str(d.get("version") or "1.0"),
                    "author": str(d.get("author") or "Community"),
                    "description": str(d.get("description") or ""),
                    "description_en": str(d.get("description_en") or d.get("description") or ""),
                    "base_stage_id": bs,
                    "weather_type": str(vis.get("weather_type") or "none"),
                    "lane_mode": str(rul.get("lane_mode") or "dual"),
                    "gimmick_count": len(gims),
                    "has_bgm": "bgm.wav" in names,
                    "size_kb": round(fp.stat().st_size / 1024.0, 1),
                })
        except Exception:
            continue
    return out


def install_stage_mod_bytes_launcher(
    zip_bytes: bytes,
    *,
    mods_root: Path | None = None,
    override_id: str | None = None,
) -> dict[str, Any]:
    """Pure-stdlib validation & installation of a `.yyhstage` Stage Mod into `stage_mods/`."""
    base = mods_root if mods_root is not None else STAGE_MODS_DIR
    base.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        stage_member: zipfile.ZipInfo | None = None
        for info in zf.infolist():
            raw_n = info.filename.replace("\\", "/")
            if raw_n.startswith("/") or (len(raw_n) >= 2 and raw_n[1] == ":"):
                raise ValueError(f"安全拦截：地图 Mod 包内含非法绝对路径 ({info.filename})！")
            parts = [seg for seg in raw_n.split("/") if seg and seg != "."]
            if any(seg == ".." for seg in parts):
                raise ValueError(f"安全拦截：地图 Mod 包内含非法路径穿越 ({info.filename})！")
            if info.is_dir() or not parts:
                continue
            fname = parts[-1].lower()
            ext = Path(fname).suffix.lower()
            if ext in _CHAR_MOD_FORBIDDEN_EXTS:
                raise ValueError(f"安全拦截：地图 Mod 包中禁止包含可执行/脚本文件 ({info.filename})！")
            if ext in _CHAR_MOD_ROM_EXTS or (ext == ".md" and fname != "readme.md"):
                raise ValueError(f"合规拦截：地图 Mod 包中严禁包含 ROM 镜像文件 ({info.filename})！")
            if ext == ".bin" and info.file_size >= 512:
                with zf.open(info, "r") as bf:
                    hdr = bf.read(512)
                if b"SEGA MEGA DRIVE" in hdr or b"SEGA GENESIS" in hdr:
                    raise ValueError(f"合规拦截：检测到疑似 MD ROM 镜像文件 ({info.filename})！")
            if fname == "stage.json" and len(parts) <= 2:
                stage_member = info
        if stage_member is None:
            raise ValueError("无效的 .yyhstage 地图 Mod：缺少 stage.json")
        d = json.loads(zf.read(stage_member).decode("utf-8"))
        mod_id = _sanitize_stage_mod_id(override_id or (d.get("id") if isinstance(d, dict) else "") or "stage_mod")
        dst = base / f"{mod_id}.yyhstage"
        dst.write_bytes(zip_bytes)
        gims = [g for g in (d.get("gimmicks") or []) if isinstance(g, dict) and g.get("enabled", True)] if isinstance(d, dict) else []
        return {
            "ok": True,
            "id": mod_id,
            "path": str(dst.resolve()),
            "name": str((d.get("name") if isinstance(d, dict) else None) or mod_id),
            "name_en": str((d.get("name_en") if isinstance(d, dict) else None) or (d.get("name") if isinstance(d, dict) else None) or mod_id),
            "gimmick_count": len(gims),
            "size_kb": round(len(zip_bytes) / 1024.0, 1),
        }


def import_stage_mod_file(src_path: Path, *, mods_root: Path | None = None) -> dict[str, Any]:
    """Validate and install a `.yyhstage` Stage Mod into `stage_mods/`."""
    return install_stage_mod_bytes_launcher(Path(src_path).read_bytes(), mods_root=mods_root or STAGE_MODS_DIR)


def remove_stage_mod_launcher(mod_id: str, *, mods_root: Path | None = None) -> Path | bool:
    """Safe non-destructive archive removal of a Stage Mod into `stage_mods/archived/`."""
    base = mods_root if mods_root is not None else STAGE_MODS_DIR
    clean_id = _sanitize_stage_mod_id(mod_id)
    p = base / f"{clean_id}.yyhstage"
    if not p.exists():
        return False
    arch_dir = base / "archived"
    arch_dir.mkdir(parents=True, exist_ok=True)
    dst = arch_dir / p.name
    if dst.exists():
        dst.unlink()
    p.replace(dst)
    return dst


def resolve_stage_mod_path(stage_spec: str | Path | None, *, mods_root: Path | None = None) -> Path | None:
    """Resolve `stage_mod:<id>`, installed Stage Mod ID, or explicit `.yyhstage` path."""
    if not stage_spec:
        return None
    s = str(stage_spec).strip()
    if not s:
        return None
    if s.lower().startswith("stage_mod:"):
        s = s[len("stage_mod:") :].strip()
    p = Path(s)
    if p.is_file() and p.suffix.lower() == ".yyhstage":
        return p.resolve()
    base = mods_root if mods_root is not None else STAGE_MODS_DIR
    cand = base / (s if s.lower().endswith(".yyhstage") else f"{s}.yyhstage")
    if cand.is_file():
        return cand.resolve()
    return None


def extract_stage_mod_for_runtime(yyhstage_path: Path) -> tuple[Path, dict[str, Any]]:
    """Extract a `.yyhstage` archive to an ephemeral cache dir for `yyh_hd.dll` (`stage_mod=<dir>`)."""
    raw = Path(yyhstage_path).read_bytes()
    digest = hashlib.sha1(raw).hexdigest()[:10]
    mod_id = _sanitize_stage_mod_id(Path(yyhstage_path).stem)
    out_dir = Path(tempfile.gettempdir()) / f"yyh_stage_rt_{mod_id}_{digest}"
    stage_json_p = out_dir / "stage.json"
    if stage_json_p.is_file():
        try:
            return out_dir, json.loads(stage_json_p.read_text(encoding="utf-8"))
        except Exception:
            pass
    out_dir.mkdir(parents=True, exist_ok=True)
    allowed = {"stage.json", "plane_b.png", "plane_a.png", "overlay.png", "thumbnail.png", "bgm.wav"}
    with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
        for m in zf.infolist():
            if m.is_dir():
                continue
            parts = [seg for seg in m.filename.replace("\\", "/").split("/") if seg and seg != "."]
            if not parts or any(seg == ".." for seg in parts):
                continue
            fl = parts[-1].lower()
            if fl in allowed and len(parts) <= 2:
                (out_dir / fl).write_bytes(zf.read(m))
    if not stage_json_p.is_file():
        raise ValueError(f"无效的地图 Mod ({yyhstage_path.name}): 缺少 stage.json")
    cfg = json.loads(stage_json_p.read_text(encoding="utf-8"))
    return out_dir, cfg


def import_any_mod_archive(
    src_path: Path,
    *,
    lang: str = "zh",
    packs_root: Path | None = None,
    mods_root: Path | None = None,
    stage_mods_root: Path | None = None,
) -> tuple[str, dict[str, Any]]:
    """Auto-classify & safely import an HD Pack (.zip/.yyhpack), Character Mod (.yyhchar), or Stage Mod (.yyhstage)."""
    ms = _get_mod_subs_mod()
    kind, mod_bytes = ms.inspect_local_mod_archive(Path(src_path))
    if kind == "stage_mod" and mod_bytes is not None:
        info = install_stage_mod_bytes_launcher(mod_bytes, mods_root=stage_mods_root or STAGE_MODS_DIR)
        return "stage_mod", info
    if kind == "char_mod" and mod_bytes is not None:
        info = install_char_mod_bytes_launcher(mod_bytes, mods_root=mods_root or CHAR_MODS_DIR)
        return "char_mod", info
    info = import_hd_pack_zip(Path(src_path), packs_root=packs_root, lang=lang)
    return "hd_pack", info


def remove_char_mod_launcher(mod_id: str, *, mods_root: Path | None = None) -> Path | bool:
    """Pure-stdlib safe archive removal of a Character Mod into `char_mods/archived/`."""
    base = mods_root if mods_root is not None else CHAR_MODS_DIR
    clean_id = _sanitize_char_mod_id(mod_id)
    p = base / f"{clean_id}.yyhchar"
    if not p.exists():
        return False
    arch_dir = base / "archived"
    arch_dir.mkdir(parents=True, exist_ok=True)
    dst = arch_dir / p.name
    if dst.exists():
        dst.unlink()
    p.replace(dst)
    return dst


def resolve_char_mod_path(mod_spec: str | Path | None) -> Path | None:
    """Resolve either an explicit `.yyhchar` file path or an installed Mod ID in `char_mods/`."""
    if not mod_spec:
        return None
    s = str(mod_spec).strip()
    if not s:
        return None
    p = Path(s)
    if p.is_file():
        return p.resolve()
    cand = CHAR_MODS_DIR / (s if s.endswith(".yyhchar") else f"{s}.yyhchar")
    if cand.is_file():
        return cand.resolve()
    return None


def prepare_runtime_char_mod_patch(
    mod_path: Path,
    rom_path: Path,
    rom_crc32: str,
    *,
    target_slot: int = 3,
    used_vanilla_slots: set[int] | None = None,
) -> Path:
    """Strictly verify the player's Official ROM and build an ephemeral `.yyhpatch` delta in `%TEMP%`.
    ZERO modified `.md` ROM file is ever written to disk!
    """
    return prepare_runtime_multi_mod_patch(
        [(target_slot, mod_path)],
        used_vanilla_slots=used_vanilla_slots or set(),
        rom_path=rom_path,
        rom_crc32=rom_crc32,
    )


def prepare_runtime_multi_mod_patch(
    mod_assignments: list[tuple[int, Path]],
    used_vanilla_slots: set[int],
    rom_path: Path,
    rom_crc32: str,
) -> Path:
    """Strictly verify the player's Official ROM and build a unified 1..4 Mod `.yyhpatch` delta in `%TEMP%`.
    For 1 Mod -> 3MB compatible; for 2..4 simultaneous Mods -> volatile 4MB in-RAM expansion (`yyh_hd.dll`).
    ZERO modified `.md` ROM file is ever written to disk!
    """
    crc_up = (rom_crc32 or "").upper()
    if crc_up not in VERIFIED_ROMS:
        raise ValueError(
            f"合规拦截：当前 ROM (CRC32={crc_up}) 未通过官方原版校验！"
            "角色 Mod 仅允许在玩家自备的已认证官方原版 ROM 上以内存软补丁方式运行。"
        )
    try:
        from character_studio.mod_patcher import build_multi_mod_runtime_patch
    except ImportError as exc:
        raise RuntimeError(
            f"角色 Mod 实时软补丁引擎缺少依赖组件 ({exc})。\n"
            "请确认安装包包含 `character_studio/` 模块与 `Pillow (PIL)` 运行库，"
            "或改选原版角色开战。\n"
            f"(Missing Character Mod runtime compiler dependency: {exc})"
        ) from exc
    tag_parts = [f"s{sl}_{Path(mp).stem}" for sl, mp in mod_assignments]
    tag_hash = hashlib.md5(("|".join(tag_parts)).encode("utf-8")).hexdigest()[:10]
    out_patch = Path(tempfile.gettempdir()) / f"yyh_runtime_mod_{len(mod_assignments)}x_{tag_hash}_{crc_up}.yyhpatch"
    _, rep = build_multi_mod_runtime_patch(
        mod_assignments,
        used_vanilla_slots=used_vanilla_slots,
        out_patch_path=out_patch,
        base_rom_path=rom_path,
    )
    mod_desc = ", ".join(f"{m['project_id']}@slot{m['target_slot']}" for m in rep.get("mods", []))
    _console(
        f"[CharMod] Prepared in-RAM delta [{mod_desc}] ({rep['patch_bytes']:,} B, "
        f"rom=0x{rep.get('target_rom_size', 0x300000):X}, CRC32={crc_up}, zero modified ROM on disk)."
    )
    return out_patch


def _spawn_hd_client(cfg_path: Path) -> subprocess.Popen[bytes]:
    """Spawn L3 HD-2D OpenGL 3.3 client as pure DLL inside official signed pythonw.exe (zero custom .exe)."""
    cflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    if HD_CLIENT_DLL.exists():
        py_cur = Path(sys.executable)
        py_w = py_cur.with_name("pythonw.exe")
        host_py = str(py_w if (sys.platform == "win32" and py_w.exists()) else py_cur)
        return subprocess.Popen(
            [host_py, str(Path(__file__).resolve()), "--run-hd-cfg", str(cfg_path)],
            cwd=str(HD_CLIENT_DLL.parent),
            creationflags=cflags,
        )
    return subprocess.Popen(
        [str(HD_CLIENT_EXE), "--ai-cfg", str(cfg_path)],
        cwd=str(HD_CLIENT_EXE.parent),
        creationflags=cflags,
    )
BASE_CONFIG = ROOT / "emulator" / "config.ini"
PLAY_CONFIG = ROOT / "emulator" / "yyh_play_config.ini"
ROMS_DIR = ROOT / "roms"
ROM_PATH = ROMS_DIR / "YuYuHakusho_MakyouToitsusen_Japan.md"
LUA_SCRIPT = ROOT / "lua" / "play_vs_ai.lua"
LUA_BOOTSTRAP_SCRIPT = ROOT / "lua" / "bootstrap_states.lua"
LUA_CFG_PATH = ROOT / "lua" / "play_vs_ai_cfg.lua"
LIVE_STATES_DIR = ROOT / "states" / "live"
LOG_PATH = ROOT / "logs" / "play_vs_ai.log"
SETTINGS_PATH = ROOT / "user_settings.json"
REPLAYS_DIR = ROOT / "replays"
STARRED_REPLAYS_DIR = REPLAYS_DIR / "starred"
MAX_AUTO_REPLAYS = 200

# 100% byte-verified & BizHawk-verified ROM signatures (zero combat engine drift)
VERIFIED_ROMS: dict[str, tuple[str, str]] = {
    "71CEAC6F": ("green", "日版原版（100% 原生适配 · 名人堂认证）"),
    "FE3FB8EE": ("green", "巴西官方版《Sunset Fighters》（100% 战斗引擎原生适配）"),
    "3AFFA6CC": ("green", "模拟天下简体中文版（100% 原生适配）"),
}
# Verified ROMs sharing identical cold-boot VBlank timing / PRNG seed for zero-desync cross-ROM replay
REPLAY_COMPAT_GROUPS: tuple[frozenset[str], ...] = (
    frozenset({"71CEAC6F", "3AFFA6CC"}),
)

# Keyboard & gamepad binding definitions (BizHawk GPGX Genesis Controller token names)
KB_ACTIONS: tuple[tuple[str, str, str], ...] = (
    ("Up", "P1 Up", "上（跳跃）"),
    ("Down", "P1 Down", "下（下蹲）"),
    ("Left", "P1 Left", "左移"),
    ("Right", "P1 Right", "右移"),
    ("A", "P1 A", "轻攻 / 必杀 (A)"),
    ("B", "P1 B", "重攻 / 长按聚气 (B)"),
    ("C", "P1 C", "防御 (C)"),
    ("X", "P1 X", "后撤步 (X)"),
    ("Y", "P1 Y", "前后换线 (Y)"),
    ("Z", "P1 Z", "前冲 (Z)"),
    ("Start", "P1 Start", "暂停 / 确认 (Start)"),
    ("Mode", "P1 Mode", "Mode 键"),
)

KB_PRESET_WASD: dict[str, str] = {
    "Up": "W", "Down": "S", "Left": "A", "Right": "D",
    "A": "J", "B": "K", "C": "L",
    "X": "U", "Y": "I", "Z": "O",
    "Start": "Enter", "Mode": "H",
}

KB_PRESET_ARROWS: dict[str, str] = {
    "Up": "Up", "Down": "Down", "Left": "Left", "Right": "Right",
    "A": "Z", "B": "X", "C": "C",
    "X": "A", "Y": "S", "Z": "D",
    "Start": "Enter", "Mode": "E",
}

DEFAULT_PAD_TOKENS: dict[str, tuple[str, ...]] = {
    "P1 Up": ("J1 POV1U", "X1 DpadUp", "X1 LStickUp"),
    "P1 Down": ("J1 POV1D", "X1 DpadDown", "X1 LStickDown"),
    "P1 Left": ("J1 POV1L", "X1 DpadLeft", "X1 LStickLeft"),
    "P1 Right": ("J1 POV1R", "X1 DpadRight", "X1 LStickRight"),
    "P1 A": ("J1 B1", "X1 X"),
    "P1 B": ("J1 B2", "X1 A"),
    "P1 C": ("J1 B4", "X1 Y"),
    "P1 X": ("J1 B3", "X1 B"),
    "P1 Y": ("J1 B5", "X1 LeftShoulder"),
    "P1 Z": ("J1 B6", "X1 RightShoulder"),
    "P1 Start": ("J1 B10", "X1 Start"),
    "P1 Mode": ("J1 B9", "X1 Back"),
}

# Clean default per-action gamepad binding (stored in user_settings.json["custom_pad"])
PAD_PRESET_DEFAULT: dict[str, list[str]] = {
    "Up": ["X1 DpadUp", "X1 LStickUp", "J1 POV1U"],
    "Down": ["X1 DpadDown", "X1 LStickDown", "J1 POV1D"],
    "Left": ["X1 DpadLeft", "X1 LStickLeft", "J1 POV1L"],
    "Right": ["X1 DpadRight", "X1 LStickRight", "J1 POV1R"],
    "A": ["X1 X", "J1 B1"],
    "B": ["X1 A", "J1 B2"],
    "C": ["X1 Y", "J1 B4"],
    "X": ["X1 B", "J1 B3"],
    "Y": ["X1 LeftShoulder", "J1 B5"],
    "Z": ["X1 RightShoulder", "J1 B6"],
    "Start": ["X1 Start", "J1 B10"],
    "Mode": ["X1 Back", "J1 B9"],
}

# Fighting-game trigger layout (LT=换线, RT=前冲, LB=后撤, RB=防御)
PAD_PRESET_TRIGGERS: dict[str, list[str]] = {
    "Up": ["X1 DpadUp", "X1 LStickUp", "J1 POV1U"],
    "Down": ["X1 DpadDown", "X1 LStickDown", "J1 POV1D"],
    "Left": ["X1 DpadLeft", "X1 LStickLeft", "J1 POV1L"],
    "Right": ["X1 DpadRight", "X1 LStickRight", "J1 POV1R"],
    "A": ["X1 X", "J1 B1"],
    "B": ["X1 A", "J1 B2"],
    "C": ["X1 RightShoulder", "J1 B6"],
    "X": ["X1 LeftShoulder", "J1 B5"],
    "Y": ["X1 LeftTrigger", "J1 B7"],
    "Z": ["X1 RightTrigger", "J1 B8"],
    "Start": ["X1 Start", "J1 B10"],
    "Mode": ["X1 Back", "J1 B9"],
}

PAD_TOKEN_LABELS: dict[str, str] = {
    "X1 DpadUp": "十字键↑",
    "X1 DpadDown": "十字键↓",
    "X1 DpadLeft": "十字键←",
    "X1 DpadRight": "十字键→",
    "X1 LStickUp": "左摇杆↑",
    "X1 LStickDown": "左摇杆↓",
    "X1 LStickLeft": "左摇杆←",
    "X1 LStickRight": "左摇杆→",
    "X1 RStickUp": "右摇杆↑",
    "X1 RStickDown": "右摇杆↓",
    "X1 RStickLeft": "右摇杆←",
    "X1 RStickRight": "右摇杆→",
    "X1 A": "A / 叉",
    "X1 B": "B / 圆圈",
    "X1 X": "X / 方块",
    "X1 Y": "Y / 三角",
    "X1 LeftShoulder": "LB / L1",
    "X1 RightShoulder": "RB / R1",
    "X1 LeftTrigger": "LT / L2",
    "X1 RightTrigger": "RT / R2",
    "X1 Start": "Start",
    "X1 Back": "Back / Select",
    "X1 LeftThumb": "L3 (按下左摇杆)",
    "X1 RightThumb": "R3 (按下右摇杆)",
    "J1 POV1U": "十字键↑",
    "J1 POV1D": "十字键↓",
    "J1 POV1L": "十字键←",
    "J1 POV1R": "十字键→",
}


PAD_TOKEN_LABELS_EN: dict[str, str] = {
    "X1 DpadUp": "D-Pad ↑",
    "X1 DpadDown": "D-Pad ↓",
    "X1 DpadLeft": "D-Pad ←",
    "X1 DpadRight": "D-Pad →",
    "X1 LStickUp": "L-Stick ↑",
    "X1 LStickDown": "L-Stick ↓",
    "X1 LStickLeft": "L-Stick ←",
    "X1 LStickRight": "L-Stick →",
    "X1 RStickUp": "R-Stick ↑",
    "X1 RStickDown": "R-Stick ↓",
    "X1 RStickLeft": "R-Stick ←",
    "X1 RStickRight": "R-Stick →",
    "X1 A": "A / Cross",
    "X1 B": "B / Circle",
    "X1 X": "X / Square",
    "X1 Y": "Y / Triangle",
    "X1 LeftShoulder": "LB / L1",
    "X1 RightShoulder": "RB / R1",
    "X1 LeftTrigger": "LT / L2",
    "X1 RightTrigger": "RT / R2",
    "X1 Start": "Start",
    "X1 Back": "Back / Select",
    "X1 LeftThumb": "L3 (L-Stick Press)",
    "X1 RightThumb": "R3 (R-Stick Press)",
    "J1 POV1U": "D-Pad ↑",
    "J1 POV1D": "D-Pad ↓",
    "J1 POV1L": "D-Pad ←",
    "J1 POV1R": "D-Pad →",
}

KB_ACTION_LABELS_EN: dict[str, str] = {
    "Up": "Up (Jump)",
    "Down": "Down (Crouch)",
    "Left": "Move Left",
    "Right": "Move Right",
    "A": "Light / Special (A)",
    "B": "Heavy / Charge (B)",
    "C": "Guard (C)",
    "X": "Backdash (X)",
    "Y": "Lane Swap (Y)",
    "Z": "Forward Dash (Z)",
    "Start": "Pause / Confirm",
    "Mode": "Mode Button",
}


def format_pad_tokens(tokens: list[str], lang: str = "zh") -> str:
    """Human-readable label for a list of BizHawk gamepad tokens."""
    if not tokens:
        return "Unbound" if lang == "en" else "未绑定"
    lbl_map = PAD_TOKEN_LABELS_EN if lang == "en" else PAD_TOKEN_LABELS
    x_toks = [t for t in tokens if t.startswith("X1 ")]
    j_toks = [t for t in tokens if t.startswith("J1 ")]
    if x_toks:
        names: list[str] = []
        for t in x_toks[:2]:
            names.append(lbl_map.get(t, t.replace("X1 ", "")))
        return " / ".join(dict.fromkeys(names))
    if j_toks:
        t = j_toks[0]
        return lbl_map.get(t, t.replace("J1 ", "USB "))
    return tokens[0]


class WindowsGamepadPoller:
    """Zero-dependency Windows XInput (Xbox/Switch/8BitDo) + DirectInput (winmm) real-time button reader."""

    def __init__(self) -> None:
        self._xinput = None
        self._winmm = None
        if sys.platform == "win32":
            import ctypes
            for dll in ("xinput1_4.dll", "xinput1_3.dll", "xinput9_1_0.dll"):
                try:
                    self._xinput = ctypes.WinDLL(dll)
                    break
                except OSError:
                    pass
            try:
                self._winmm = ctypes.WinDLL("winmm.dll")
            except OSError:
                pass

    def poll(self, lang: str = "zh") -> tuple[bool, str, list[str]]:
        """Return (connected, device_desc, currently_pressed_bizhawk_tokens)."""
        if sys.platform != "win32":
            return False, "", []
        import ctypes
        from ctypes import wintypes

        # 1. Try XInput slots 0..3 first (most modern Windows controllers)
        if self._xinput is not None:
            class XINPUT_GAMEPAD(ctypes.Structure):
                _fields_ = [
                    ("wButtons", wintypes.WORD),
                    ("bLeftTrigger", ctypes.c_ubyte),
                    ("bRightTrigger", ctypes.c_ubyte),
                    ("sThumbLX", ctypes.c_short),
                    ("sThumbLY", ctypes.c_short),
                    ("sThumbRX", ctypes.c_short),
                    ("sThumbRY", ctypes.c_short),
                ]

            class XINPUT_STATE(ctypes.Structure):
                _fields_ = [("dwPacketNumber", wintypes.DWORD), ("Gamepad", XINPUT_GAMEPAD)]

            for idx in range(4):
                st = XINPUT_STATE()
                if self._xinput.XInputGetState(idx, ctypes.byref(st)) == 0:
                    gp = st.Gamepad
                    pressed: list[str] = []
                    bit_map = (
                        (0x0001, "X1 DpadUp"),
                        (0x0002, "X1 DpadDown"),
                        (0x0004, "X1 DpadLeft"),
                        (0x0008, "X1 DpadRight"),
                        (0x0010, "X1 Start"),
                        (0x0020, "X1 Back"),
                        (0x0040, "X1 LeftThumb"),
                        (0x0080, "X1 RightThumb"),
                        (0x0100, "X1 LeftShoulder"),
                        (0x0200, "X1 RightShoulder"),
                        (0x1000, "X1 A"),
                        (0x2000, "X1 B"),
                        (0x4000, "X1 X"),
                        (0x8000, "X1 Y"),
                    )
                    for mask, tok in bit_map:
                        if gp.wButtons & mask:
                            pressed.append(tok)
                    if gp.bLeftTrigger > 120:
                        pressed.append("X1 LeftTrigger")
                    if gp.bRightTrigger > 120:
                        pressed.append("X1 RightTrigger")
                    if gp.sThumbLY > 18000:
                        pressed.append("X1 LStickUp")
                    elif gp.sThumbLY < -18000:
                        pressed.append("X1 LStickDown")
                    if gp.sThumbLX < -18000:
                        pressed.append("X1 LStickLeft")
                    elif gp.sThumbLX > 18000:
                        pressed.append("X1 LStickRight")
                    if gp.sThumbRY > 18000:
                        pressed.append("X1 RStickUp")
                    elif gp.sThumbRY < -18000:
                        pressed.append("X1 RStickDown")
                    if gp.sThumbRX < -18000:
                        pressed.append("X1 RStickLeft")
                    elif gp.sThumbRX > 18000:
                        pressed.append("X1 RStickRight")
                    desc = f"Xbox / XInput Controller (Port {idx + 1})" if lang == "en" else f"Xbox / XInput 手柄 (端口 {idx + 1})"
                    return True, desc, pressed

        # 2. Fallback: DirectInput / Legacy USB Joystick via winmm.joyGetPosEx
        if self._winmm is not None:
            class JOYINFOEX(ctypes.Structure):
                _fields_ = [
                    ("dwSize", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD),
                    ("dwXpos", wintypes.DWORD),
                    ("dwYpos", wintypes.DWORD),
                    ("dwZpos", wintypes.DWORD),
                    ("dwRpos", wintypes.DWORD),
                    ("dwUpos", wintypes.DWORD),
                    ("dwVpos", wintypes.DWORD),
                    ("dwButtons", wintypes.DWORD),
                    ("dwButtonNumber", wintypes.DWORD),
                    ("dwPOV", wintypes.DWORD),
                    ("dwReserved1", wintypes.DWORD),
                    ("dwReserved2", wintypes.DWORD),
                ]

            for jid in range(4):
                ji = JOYINFOEX()
                ji.dwSize = ctypes.sizeof(JOYINFOEX)
                ji.dwFlags = 0xFF  # JOY_RETURNALL
                if self._winmm.joyGetPosEx(jid, ctypes.byref(ji)) == 0:
                    pressed = []
                    for b in range(16):
                        if ji.dwButtons & (1 << b):
                            pressed.append(f"J1 B{b + 1}")
                    pov = int(ji.dwPOV)
                    if pov != 65535:
                        if pov <= 2250 or pov >= 33750:
                            pressed.append("J1 POV1U")
                        elif 6750 <= pov <= 11250:
                            pressed.append("J1 POV1R")
                        elif 15750 <= pov <= 20250:
                            pressed.append("J1 POV1D")
                        elif 24750 <= pov <= 29250:
                            pressed.append("J1 POV1L")
                    desc = f"Generic USB Gamepad / Stick (Port {jid + 1})" if lang == "en" else f"通用 USB 手柄 / 摇杆 (端口 {jid + 1})"
                    return True, desc, pressed

        return False, "", []

TK_KEYSYM_TO_BIZHAWK: dict[str, str] = {
    "Return": "Enter",
    "BackSpace": "Backspace",
    "space": "Space",
    "Tab": "Tab",
    "Shift_L": "LShift",
    "Shift_R": "RShift",
    "Control_L": "LCtrl",
    "Control_R": "RCtrl",
    "Alt_L": "LAlt",
    "Alt_R": "RAlt",
    "Up": "Up",
    "Down": "Down",
    "Left": "Left",
    "Right": "Right",
    "comma": "Comma",
    "less": "Comma",
    "period": "Period",
    "greater": "Period",
    "slash": "Slash",
    "question": "Slash",
    "backslash": "Backslash",
    "bar": "Backslash",
    "semicolon": "Semicolon",
    "colon": "Semicolon",
    "apostrophe": "Apostrophe",
    "quotedbl": "Apostrophe",
    "bracketleft": "LeftBracket",
    "braceleft": "LeftBracket",
    "bracketright": "RightBracket",
    "braceright": "RightBracket",
    "minus": "Minus",
    "underscore": "Minus",
    "equal": "Equals",
    "plus": "Equals",
    "grave": "Grave",
    "asciitilde": "Grave",
    "Insert": "Insert",
    "Delete": "Delete",
    "Home": "Home",
    "End": "End",
    "Prior": "PageUp",
    "Next": "PageDown",
    "KP_0": "Keypad0",
    "KP_1": "Keypad1",
    "KP_2": "Keypad2",
    "KP_3": "Keypad3",
    "KP_4": "Keypad4",
    "KP_5": "Keypad5",
    "KP_6": "Keypad6",
    "KP_7": "Keypad7",
    "KP_8": "Keypad8",
    "KP_9": "Keypad9",
    "KP_Enter": "KeypadEnter",
    "KP_Add": "KeypadAdd",
    "KP_Subtract": "KeypadSubtract",
    "KP_Multiply": "KeypadMultiply",
    "KP_Divide": "KeypadDivide",
    "KP_Decimal": "KeypadDecimal",
}

# Windows Virtual-Key (VK) map: immune to Chinese IME turning punctuation (,/./;) into keysym="??"!
WIN_VK_TO_BIZHAWK: dict[int, str] = {
    0x08: "Backspace",
    0x09: "Tab",
    0x0D: "Enter",
    0x20: "Space",
    0x21: "PageUp",
    0x22: "PageDown",
    0x23: "End",
    0x24: "Home",
    0x25: "Left",
    0x26: "Up",
    0x27: "Right",
    0x28: "Down",
    0x2D: "Insert",
    0x2E: "Delete",
    **{0x30 + d: f"Number{d}" for d in range(10)},
    **{0x41 + i: chr(ord("A") + i) for i in range(26)},
    **{0x60 + d: f"Keypad{d}" for d in range(10)},
    0x6A: "KeypadMultiply",
    0x6B: "KeypadAdd",
    0x6D: "KeypadSubtract",
    0x6E: "KeypadDecimal",
    0x6F: "KeypadDivide",
    0xBA: "Semicolon",     # ;
    0xBB: "Equals",        # =
    0xBC: "Comma",         # ,
    0xBD: "Minus",         # -
    0xBE: "Period",        # .
    0xBF: "Slash",         # /
    0xC0: "Grave",         # `
    0xDB: "LeftBracket",   # [
    0xDC: "Backslash",     # \
    0xDD: "RightBracket",  # ]
    0xDE: "Apostrophe",    # '
}

BIZHAWK_KEY_DISPLAY: dict[str, str] = {
    "Comma": ",",
    "Period": ".",
    "Slash": "/",
    "Backslash": "\\",
    "Semicolon": ";",
    "Apostrophe": "'",
    "LeftBracket": "[",
    "RightBracket": "]",
    "Minus": "-",
    "Equals": "=",
    "Grave": "`",
    "Up": "↑",
    "Down": "↓",
    "Left": "←",
    "Right": "→",
    **{f"Number{d}": str(d) for d in range(10)},
}


def format_kb_token(tok: str) -> str:
    return BIZHAWK_KEY_DISPLAY.get(tok, tok)


def tk_event_to_bizhawk(event) -> str | None:
    """Convert Tkinter KeyPress event to exact BizHawk token (works even under Chinese IME!)."""
    keysym = getattr(event, "keysym", "") or ""
    keycode = int(getattr(event, "keycode", 0) or 0)
    # Block system hotkeys (Esc, F5/F9/F10/F11/F12)
    if keysym in ("Escape", "F5", "F9", "F10", "F11", "F12") or keycode in (0x1B, 0x74, 0x78, 0x79, 0x7A, 0x7B):
        return None
    # Distinguish Left/Right modifiers & Keypad keys (e.g. KP_Enter vs Return) via keysym first
    if keysym in ("Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R") or (
        keysym.startswith("KP_") and keysym in TK_KEYSYM_TO_BIZHAWK
    ):
        return TK_KEYSYM_TO_BIZHAWK[keysym]
    # On Windows, physical VK keycode works even when Chinese IME sends keysym="??" for , . / ;
    if sys.platform == "win32" and keycode in WIN_VK_TO_BIZHAWK:
        return WIN_VK_TO_BIZHAWK[keycode]
    if keysym in TK_KEYSYM_TO_BIZHAWK:
        return TK_KEYSYM_TO_BIZHAWK[keysym]
    if len(keysym) == 1:
        if keysym.isalpha():
            return keysym.upper()
        if keysym.isdigit():
            return f"Number{keysym}"
    return None


def _is_gamepad_or_mouse_token(tok: str) -> bool:
    t = tok.strip()
    return t.startswith(("J1 ", "J2 ", "X1 ", "X2 ", "WMouse ", "Mouse "))


def deinterleave_smd(raw: bytes) -> bytes:
    """Convert 512-byte headered interleaved Genesis .smd ROM to standard linear .md/.bin."""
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


def inspect_rom_bytes(raw: bytes, lang: str = "zh") -> tuple[bytes, str, str, str, bool]:
    """Validate & normalize Mega Drive ROM bytes -> (linear_bytes, crc32, tier, label, was_smd)."""
    if len(raw) < 512 * 1024 or len(raw) > 16 * 1024 * 1024:
        raise ValueError(tr(lang, "rom_err_size", n=f"{len(raw):,}"))
    is_smd = (len(raw) % 16384 == 512) and (b"SEGA" not in raw[0x100:0x120])
    data = deinterleave_smd(raw) if is_smd else raw
    crc32 = f"{zlib.crc32(data) & 0xFFFFFFFF:08X}"
    if crc32 in VERIFIED_ROMS:
        tier, _default_label = VERIFIED_ROMS[crc32]
        return data, crc32, tier, get_rom_label({"crc32": crc32}, lang), is_smd
    header = data[0x100:0x140]
    if (b"SEGA" not in header) and (b"YUYU" not in data[0x100:0x1A0].upper()):
        raise ValueError(tr(lang, "rom_err_header"))
    return (
        data,
        crc32,
        "yellow",
        get_rom_label({"crc32": crc32}, lang),
        is_smd,
    )


def import_rom_file(src_path: Path, *, persist_copy: bool = True, lang: str = "zh") -> dict[str, Any]:
    """Read, optionally unzip/de-interleave, validate, and remember a Mega Drive ROM."""
    src = Path(src_path)
    if not src.exists() or not src.is_file():
        raise FileNotFoundError(tr(lang, "rom_err_notfound", path=src))
    display_name = src.name
    extracted_from_zip = False
    if src.suffix.lower() == ".zip":
        with zipfile.ZipFile(src) as zf:
            candidates = [
                info for info in zf.infolist()
                if (not info.is_dir()) and info.file_size >= 512 * 1024
                and Path(info.filename).suffix.lower() in (".md", ".bin", ".gen", ".smd", ".rom", "")
            ]
            if not candidates:
                raise ValueError(tr(lang, "rom_err_zip"))
            candidates.sort(key=lambda x: x.file_size, reverse=True)
            chosen = candidates[0]
            raw = zf.read(chosen)
            display_name = Path(chosen.filename).name
            extracted_from_zip = True
    else:
        raw = src.read_bytes()

    data, crc32, tier, label, was_smd = inspect_rom_bytes(raw, lang=lang)
    ROMS_DIR.mkdir(parents=True, exist_ok=True)
    # Persist normalized ROM under roms/ so future launches never depend on original temp/download path
    in_roms_dir = False
    try:
        src.resolve().relative_to(ROMS_DIR.resolve())
        in_roms_dir = True
    except Exception:
        in_roms_dir = False

    if persist_copy and (was_smd or extracted_from_zip or not in_roms_dir):
        target = ROMS_DIR / f"yyh_rom_{crc32}.md"
        if (not target.exists()) or target.stat().st_size != len(data):
            target.write_bytes(data)
        saved_path = target
    else:
        saved_path = src

    try:
        rel_or_abs = str(saved_path.resolve().relative_to(ROOT.resolve()))
    except Exception:
        rel_or_abs = str(saved_path.resolve())

    return {
        "path": rel_or_abs,
        "abs_path": str(saved_path.resolve()),
        "name": display_name,
        "crc32": crc32,
        "size": len(data),
        "tier": tier,
        "label": label,
    }


def resolve_saved_rom(settings: dict[str, Any]) -> dict[str, Any] | None:
    """Resolve remembered ROM from settings, or auto-detect a verified ROM already in roms/."""
    saved_rel = settings.get("rom_path")
    if saved_rel:
        cand = Path(saved_rel)
        if not cand.is_absolute():
            cand = ROOT / cand
        if cand.exists() and cand.is_file():
            try:
                return import_rom_file(cand, persist_copy=False)
            except Exception:
                pass

    # Auto-detect ROM already placed in top-level roms/ directory (prefers verified CN/JP)
    if ROMS_DIR.exists():
        found: list[dict[str, Any]] = []
        for ext in ("*.md", "*.bin", "*.gen", "*.smd"):
            for f in sorted(ROMS_DIR.glob(ext)):
                if f.is_file() and f.stat().st_size >= 1024 * 1024:
                    try:
                        found.append(import_rom_file(f, persist_copy=False))
                    except Exception:
                        continue
        if found:
            found.sort(key=lambda d: (0 if d["crc32"] == "3AFFA6CC" else (1 if d["tier"] == "green" else 2)))
            return found[0]
    return None


def stage_ascii_rom(rom_path: Path, crc32: str) -> Path:
    """Copy active ROM into a pure-ASCII temp path so BizHawk never chokes on Chinese folder names."""
    dst = Path(tempfile.gettempdir()) / f"yyh_active_rom_{crc32}.md"
    if (not dst.exists()) or dst.stat().st_size != rom_path.stat().st_size:
        shutil.copy2(rom_path, dst)
    return dst


def stage_ascii_lua() -> Path:
    """Copy Lua bridge into a pure-ASCII temp path so BizHawk never chokes on Chinese folder names."""
    dst = Path(tempfile.gettempdir()) / "yyh_play_vs_ai.lua"
    shutil.copy2(LUA_SCRIPT, dst)
    return dst


def load_user_settings() -> dict[str, Any]:
    if SETTINGS_PATH.exists():
        try:
            data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def save_user_settings(data: dict[str, Any]) -> None:
    try:
        payload = json.dumps(data, ensure_ascii=False, indent=2)
        tmp_path = SETTINGS_PATH.with_suffix(".json.tmp")
        tmp_path.write_text(payload, encoding="utf-8")
        os.replace(tmp_path, SETTINGS_PATH)
    except Exception as exc:
        _console(f"[Warn] Failed to save user_settings.json: {exc}")


def check_windows_runtime_deps() -> list[str]:
    """Fast 5ms check for Microsoft VC++ 2015-2022 x64 & .NET Framework 4.8 required by BizHawk."""
    if sys.platform != "win32":
        return []
    missing: list[str] = []
    try:
        import winreg

        # 1. Check VC++ 2015-2022 x64 Redistributable
        vc_ok = False
        for reg_path in (
            r"SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64",
            r"SOFTWARE\WOW6432Node\Microsoft\VisualStudio\14.0\VC\Runtimes\x64",
        ):
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, reg_path) as k:
                    val, _ = winreg.QueryValueEx(k, "Installed")
                    if int(val) == 1:
                        vc_ok = True
                        break
            except OSError:
                pass
        if not vc_ok:
            sys32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
            if (sys32 / "vcruntime140_1.dll").exists() and (sys32 / "msvcp140.dll").exists():
                vc_ok = True
        if not vc_ok:
            missing.append("vc_redist_x64")

        # 2. Check .NET Framework 4.8 (Release >= 528040)
        dotnet_ok = False
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full") as k:
                rel, _ = winreg.QueryValueEx(k, "Release")
                if int(rel) >= 528040:
                    dotnet_ok = True
        except OSError:
            pass
        if not dotnet_ok:
            missing.append("dotnet48")
    except Exception:
        pass
    return missing


def install_vc_redist_x64(lang: str = "zh") -> tuple[bool, str]:
    """Download official Microsoft VC++ x64 Redistributable from aka.ms, verify signature, and install."""
    url = "https://aka.ms/vs/17/release/vc_redist.x64.exe"
    dst = Path(tempfile.gettempdir()) / "yyh_vc_redist.x64.exe"
    ps_script = (
        "$ErrorActionPreference='Stop';"
        f"Invoke-WebRequest -Uri '{url}' -OutFile '{dst}' -UseBasicParsing;"
        f"$sig = Get-AuthenticodeSignature '{dst}';"
        "if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notlike '*Microsoft Corporation*') {"
        "  throw 'Microsoft signature verification failed';"
        "}"
        f"$p = Start-Process -FilePath '{dst}' -ArgumentList '/install','/passive','/norestart' -Verb RunAs -Wait -PassThru;"
        "if ($p.ExitCode -notin @(0, 1638, 3010)) { throw ('Installer exit code: ' + $p.ExitCode) }"
    )
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=240,
        )
        if res.returncode == 0:
            return True, tr(lang, "dep_vc_installed_msg")
        return False, (res.stderr or res.stdout or tr(lang, "dep_vc_canceled_msg")).strip()[:300]
    except Exception as exc:
        return False, str(exc)


def _acquire_single_instance_mutex(
    wait_old_pid: int = 0,
    mutex_name: str = "Local\\YYH_AI_LiveLauncher_SingleInstance_v1",
):
    """Prevent accidental double-click launching two conflicting instances on Windows.

    When restarting right after an online update (`wait_old_pid > 0`), retries briefly
    so the exiting old process has time to release the mutex cleanly.
    """
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle.restype = ctypes.c_bool
        ERROR_ALREADY_EXISTS = 183
        attempts = 50 if wait_old_pid > 0 else 1
        for idx in range(attempts):
            ctypes.set_last_error(0)
            handle = kernel32.CreateMutexW(None, False, mutex_name)
            last_err = ctypes.get_last_error()
            if handle and last_err != ERROR_ALREADY_EXISTS:
                return handle
            if handle:
                try:
                    kernel32.CloseHandle(handle)
                except Exception:
                    pass
            if idx + 1 < attempts:
                time.sleep(0.1)
        return False
    except Exception:
        return None


def _release_single_instance_mutex(handle: Any) -> None:
    """Explicitly close the Windows single-instance mutex handle before spawning a restarted instance."""
    if sys.platform != "win32" or not handle:
        return
    try:
        import ctypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle.restype = ctypes.c_bool
        kernel32.CloseHandle(ctypes.c_void_p(int(handle)))
    except Exception:
        pass


CHAR_INFO: dict[int, tuple[str, str]] = {
    14: ("幻海", "Genkai"),
    16: ("藏马", "Kurama"),
    18: ("桑原", "Kuwabara"),
    20: ("浦饭幽助", "Yusuke"),
    22: ("飞影", "Hiei"),
    24: ("仙水", "Sensui"),
    26: ("阵", "Jin"),
    28: ("树", "Itsuki"),
    30: ("户愚吕兄", "Elder Toguro"),
    32: ("酎", "Chu"),
    34: ("户愚吕弟", "Toguro"),
}
CHAR_IDS = tuple(CHAR_INFO.keys())
CHAR_TO_ROM_IDX: dict[int, int] = {cid: (cid - 12) // 2 for cid in CHAR_IDS}

STAGE_INFO: tuple[tuple[int, str], ...] = (
    (-1, "随机场地"),
    (0, "暗黑武术会场"),
    (2, "四圣兽迷宫城"),
    (4, "次元亚空间"),
    (6, "魔界高原"),
    (8, "入魔洞窟 (仙水)"),
    (10, "幽暗密林"),
    (12, "异次元废墟 (树)"),
    (14, "月下荒野"),
)
STAGE_INFO_EN: tuple[tuple[int, str], ...] = (
    (-1, "Random Stage"),
    (0, "Dark Tournament Arena"),
    (2, "Maze Castle"),
    (4, "Subspace Dimension"),
    (6, "Demon World Plateau"),
    (8, "Sensui's Cave"),
    (10, "Dark Forest"),
    (12, "Dimensional Ruins (Itsuki)"),
    (14, "Moonlit Wilderness"),
)
VALID_STAGE_IDS = {sid for sid, _ in STAGE_INFO if sid >= 0}


STYLE_INFO: tuple[tuple[int, str, str], ...] = (
    (-1, "随机分身（每局自动切换 4 种涌现生态位）", "RAND"),
    (0, "全能纳什（V3.0生态位0 · 均衡压制巅峰）", "NASH"),
    (1, "破Boss反压（V3.0生态位1 · 抗高压反打）", "ANTI"),
    (2, "破防进攻（V3.0生态位2 · 撕裂防线）", "BRKR"),
    (3, "乱战奇袭（V3.0生态位3 · 多变节奏）", "WILD"),
)
STYLE_INFO_EN: tuple[tuple[int, str, str], ...] = (
    (-1, "Random Persona (Auto-rotate 4 emergent niches)", "RAND"),
    (0, "All-Rounder (V3.0 Niche 0 · Nash peak)", "NASH"),
    (1, "Anti-Boss (V3.0 Niche 1 · Anti-pressure)", "ANTI"),
    (2, "Guard-Breaker (V3.0 Niche 2 · Offense)", "BRKR"),
    (3, "Wildcard (V3.0 Niche 3 · Unpredictable)", "WILD"),
)
STYLE_SHORT: dict[int, str] = {sid: short for sid, _, short in STYLE_INFO if sid >= 0}


# ---- Extensible Internationalization (ZH / EN; ready for PT-BR / ES) --------
def detect_default_lang() -> str:
    """Auto-detect OS UI language: Chinese Windows -> 'zh', all other locales -> 'en'."""
    if sys.platform == "win32":
        try:
            import ctypes
            lang_id = int(ctypes.windll.kernel32.GetUserDefaultUILanguage())
            if (lang_id & 0x3FF) == 0x04:  # LANG_CHINESE (zh-CN / zh-TW / zh-HK / zh-SG)
                return "zh"
            return "en"
        except Exception:
            pass
    try:
        import locale
        loc = (locale.getlocale()[0] or "").lower()
        return "zh" if loc.startswith("zh") else "en"
    except Exception:
        return "en"


I18N: dict[str, dict[str, str]] = {
    "zh": {
        "win_title": f"幽游白书 · 魔强统一战 — AI 实战启动器 v{LAUNCHER_VERSION}",
        "hdr_title": "幽游白书 · 魔强统一战 — AI 实时实战",
        "hdr_sub": "经典 MD 四人格斗  ·  纯 CPU 60fps 原声对战",
        "btn_help": "📖 使用指南",
        "btn_help_card": "📖 完整新手手册 →",
        "btn_update_check": "🔄 检查更新",
        "btn_update_new": "⬆ 新版本 v{ver}",
        "status_updated_ok": "✅ 客户端已成功在线更新至 v{ver}！",
        "btn_advanced": "⚙ 高级",
        "pill_manual_on": "⚠ 手动进局已开启",
        "pill_hitbox_on": "🔍 判定框调试: 开",
        "btn_pick_rom": "选择 / 更换 ROM",
        "rom_missing": "未加载游戏 ROM — 请点击右侧【选择 / 更换 ROM】导入（支持 .md / .bin / .gen / .smd / .zip，只需导入一次）",
        "rom_loaded": "已加载 ROM：{label}  [{fname}]",
        "rom_71CEAC6F": "日版原版（100% 原生适配 · 名人堂认证）",
        "rom_FE3FB8EE": "巴西官方版《Sunset Fighters》（100% 战斗引擎原生适配）",
        "rom_3AFFA6CC": "模拟天下简体中文版（100% 原生适配）",
        "rom_other": "其它版本/改版 ROM（CRC32: {crc} · 兼容放行）",
        "btn_start": "▶ 启动实战",
        "btn_stop": "■ 结束当前对局",
        "btn_replays": "对局回放库",
        "bar_hotkeys": "F1 切高清/CRT/原版  |  Alt+Enter 全屏  |  F5 秒重开  |  F9 随机换将  |  F11 暂停/接管 AI",
        "card1_title": "1. 选择实战模式",
        "mode_1v1_title": "1v1 人机单挑（你 1P vs AI 2P）",
        "mode_1v1_desc": "你操控 1P，AI 自动接管 2P 与你单挑对决！支持键盘与手柄即插即用。",
        "mode_2v2_title": "2v2 组队开黑（你 + AI 队友 vs 双最高难度电脑）",
        "mode_2v2_desc": "你操控 1P，AI 自动接管 2P 作为你的队友并肩作战，挑战双最高难度电脑。",
        "mode_1v3_title": "1v3 观战 / 随时接管（AI 独战 3 最高难度电脑）",
        "mode_1v3_desc": "AI 自动接管 1P 一打三最高难度电脑，随时按 F11 可接管 1P 亲自下场或呼叫救场。",
        "mode_ai_vs_ai_title": "1v1 AI 巅峰表演赛（AI 1P vs AI 2P）",
        "mode_ai_vs_ai_desc": "AI 自动同时接管 1P 与 2P 展开 60fps 实战内战，随时按 F11 可接管 1P 亲自上阵。",
        "chk_1v3_human": "1v3 开局直接由我操控 1P（按 F11 可随时呼叫 AI 救场）",
        "card2_title": "2. 选择 AI 强度",
        "preset_v22_master_title": "V3.0 旗舰宗师 · 4f 巅峰",
        "preset_v22_master_desc": "单局「事不过三」深度自适应 + 错线 0 空挥秒归位 + 单线自愈 + 超杀命中飙升至 81–86%（正面 62.7% / +27.6 HP 击败 V2.8，8 大人类压测全胜）。",
        "preset_v22_pro_title": "V3.0 旗舰高手 · 8f（推荐试打）",
        "preset_v22_pro_desc": "社区纯净规范 + 8帧拟人立回 + 2.0h 24% 自适应/远程/陷阱深度蒸馏（局中变招吃招率骤降 60%，15/16 抗远程与抗凌空刃全胜）。",
        "preset_v22_veteran_title": "V3.0 旗舰进阶 · 12f",
        "preset_v22_veteran_desc": "12帧常规人类反应节奏，支持单局在线适应、错线秒归位、原生黄星摇醒与涌现4分身（vs V6.4纯净 63.6%）。",
        "preset_v22_casual_title": "V3.0 旗舰休闲 · 16f",
        "preset_v22_casual_desc": "16帧宽松反应窗口，留有充足破防空间，全档抗远程与单线抗凌空刃均达 100% 胜率（vs 最高电脑 88.6%）。",
        "preset_pragmatic_title": "旧版功利派 (V3.3)",
        "preset_pragmatic_desc": "旧版全开放规则（含冲B压制），以极限胜率为唯一目标，可用于与 V3.0 纯净版对照体验。",
        "preset_agile_title": "旧版灵活派 (V6.4)",
        "preset_agile_desc": "旧版全开放规则 + 4流派风格模型，招式华丽但含高频冲B压制。",
        "preset_sparring_title": "旧版陪练 (V2.3)",
        "preset_sparring_desc": "早期陪练模型，节奏较温和。",
        "chk_single_lane": "单线纯净模式（禁换线，纯单线立回切磋）",
        "lbl_style": "战斗流派:",
        "card3_title": "3. 阵容、场地与按键设置",
        "random_char": "随机角色",
        "slot_p1_you": "我方 1P:",
        "slot_p1_ai": "AI 1P:",
        "slot_p2_ai": "AI 2P:",
        "slot_p2_ally": "AI队友 2P:",
        "slot_cp1": "敌方 CP1:",
        "slot_cp2": "敌方 CP2:",
        "slot_cp3": "敌方 CP3:",
        "lbl_stage": "对战场地:",
        "lbl_scheme": "按键方案:",
        "scheme_wasd": "WASD 推荐",
        "scheme_arrows": "方向键街机",
        "scheme_custom": "自定义",
        "btn_kb_cfg": "自定义键盘按键",
        "btn_pad_cfg": "自定义手柄按键",
        "lbl_zoom": "画面缩放:",
        "lbl_render": "高清渲染:",
        "chk_hd": "启用程序化高清 HD-2D（内置零素材 · F1 实时切原版/CRT）",
        "lbl_hd_packs": "高清扩展包:",
        "btn_hd_packs": "管理 / 导入扩展包 (.zip)",
        "hdp_pill_proc": "内置程序化 HD-2D（未启用外部扩展包）",
        "hdp_pill_active": "已叠加 {n} 个扩展包（{layers}）",
        "hdp_layer_stages": "舞台 {n}/8",
        "hdp_layer_portraits": "头像 {n}/11",
        "hdp_layer_l4": "L4角色 ×{n}",
        "hdp_title": "高清扩展包管理（模块化 Mod）",
        "hdp_hdr": "高清扩展包管理 · Modular HD Packs",
        "hdp_count": "内置程序化 + 已启用 {n}/{tot} 个扩展包",
        "hdp_sub": "启动器默认内置 100% 纯程序化高清 HD-2D（无需任何外部素材）。你可在此导入社区外部 .zip 高清扩展包（支持 L3 舞台/头像、L4 高清角色多包叠加；缺失资源自动回退内置程序化高清）。",
        "hdp_empty": "尚未安装外部高清扩展包\n\n当前默认运行内置【零素材程序化 HD-2D 引擎】（实时反抖动 xBRZ-4x 舞台 + Cel-Ink 人物 + 高清矢量 HUD）。\n点击下方【+ 导入扩展包 (.zip)】即可导入社区 L3 舞台/头像包或 L4 高清角色包。",
        "hdp_btn_import": "+ 导入扩展包 (.zip)",
        "hdp_btn_folder": "打开扩展包目录",
        "hdp_btn_refresh": "刷新列表",
        "hdp_btn_remove": "删除",
        "hdp_btn_close": "完成关闭",
        "mod_status_on": "● 已启用",
        "mod_status_off": "○ 已禁用",
        "mod_btn_enable": "▶ 启用",
        "mod_btn_disable": "⏸ 禁用",
        "mod_btn_enable_all": "全部启用",
        "mod_btn_disable_all": "全部禁用",
        "mod_bar_hd": "已启用 {on} / {tot} 个高清扩展包（禁用后保留本地文件，随时可重新启用）",
        "mod_bar_char": "已启用 {on} / {tot} 个角色 Mod（禁用后暂不出现在选人栏，文件保留随时可启用）",
        "mod_bar_stage": "已启用 {on} / {tot} 个自定义地图 Mod（启用后直接出现在主界面「对战场地」下拉栏，支持双层高清、天气与地形机关）",
        "subs_inst_on": "✔ 已安装 · 已启用",
        "subs_inst_off": "○ 已安装 · 已禁用",
        "hdp_dlg_title": "选择高清扩展包压缩包 (.zip / .yyhpack)",
        "hdp_dlg_ft1": "高清扩展包压缩包 (*.zip;*.yyhpack)",
        "hdp_import_ok_title": "扩展包导入成功",
        "hdp_import_ok_msg": "已成功导入并自动启用扩展包：\n\n{name} (v{ver})\n内容：{layers}\n\n下次点击【▶ 启动实战】或播放回放时立即生效！",
        "hdp_import_err_title": "扩展包导入失败",
        "hdp_import_err_msg": "无法导入所选文件：\n\n{exc}",
        "hdp_rm_title": "确认删除扩展包",
        "hdp_rm_msg": "确定要删除外部高清扩展包「{name}」吗？\n删除后将自动回退到内置程序化 HD-2D。",
        "hdp_priority": "优先级 {p}",
        "lbl_char_mods": "角色 Mod:",
        "btn_char_mods": "管理 / 导入角色 Mod (.yyhchar)",
        "cm_pill_none": "原版默认 11 角色（未挂载角色 Mod）",
        "cm_pill_active": "已挂载：{name}（纯内存热加载 · 不改原版 ROM）",
        "cm_title": "角色 Mod 管理（合规纯内存热挂载）",
        "cm_hdr": "社区角色 Mod 管理 · Character Mods (.yyhchar)",
        "cm_sub": "🔒 零 ROM 修改动态扩容模式：所有已导入的 .yyhchar 角色 Mod 均已直接加入主界面 1P/2P/3P/4P 选人下拉框！开战时仅在内存中自动借用本局未出战的空闲槽位并动态扩容至 4MB（最高支持 4 个不同角色 Mod 同屏乱斗，绝不挤掉浦饭等原版 11 角色）。",
        "cm_vanilla": "原版默认 11 角色（不加载任何角色 Mod）",
        "cm_empty_hint": "尚未导入角色 Mod。点击下方【+ 导入角色 Mod (.yyhchar)】或【🎨 打开角色工坊】制作/安装你的第一个原创角色 Mod！",
        "cm_btn_import": "+ 导入角色 Mod (.yyhchar)",
        "cm_btn_studio": "🎨 打开角色工坊",
        "cm_btn_folder": "打开 Mod 目录",
        "cm_btn_refresh": "刷新列表",
        "cm_btn_remove": "移出列表",
        "cm_btn_close": "完成关闭",
        "cm_dlg_title": "选择角色 Mod 分享包 (.yyhchar)",
        "cm_dlg_ft1": "角色工坊 Mod 包 (*.yyhchar;*.zip)",
        "cm_import_ok_title": "角色 Mod 导入成功",
        "cm_import_ok_msg": "已成功导入角色 Mod：\n\n{name}（{kb} KB，0 字节原版 ROM）\n\n已加入全部 1P/2P/3P/4P 选人下拉框并自动为 1P 选中「★ {name} [Mod]」（原版浦饭幽助等 11 角色全部完整保留），点击【▶ 启动实战】即可游玩！",
        "cm_import_err_title": "角色 Mod 导入失败",
        "cm_import_err_msg": "无法导入所选 Mod 包：\n\n{exc}",
        "cm_rm_title": "移出角色 Mod",
        "cm_rm_msg": "确定将角色 Mod「{name}」从已加载列表移出吗？\n\n安全保护：不会永久删除你的 .yyhchar 文件，将自动移至 char_mods/archived/ 归档备份，随时可点【+ 导入角色 Mod】重新导入。",
        "cm_unverified_rom_title": "需要已认证官方原版 ROM",
        "cm_unverified_rom_msg": "你当前对局选择了角色 Mod，但所选 ROM 未通过官方原版签名校验！\n\n为确保合规，角色 Mod 仅支持在玩家自备的已认证官方原版 ROM（日版 71CEAC6F / 巴西官方 FE3FB8EE / 认证中文 3AFFA6CC）上以内存软补丁方式加载。\n请先切换为已认证官方 ROM，或在选人栏改选原版角色后再启动。",
        "lbl_mods_hub": "Mods 扩展:",
        "btn_mods_hub": "🧩 Mods 扩展中心（高清 / 角色 / 地图 / 订阅）",
        "mods_sum_vanilla": "纯净默认（内置程序化 HD-2D · 原版 11 角色 · 原版 8 场地）",
        "mods_sum_hd": "高清 {n} 包（{layers}）",
        "mods_sum_hd_proc": "高清: 内置程序化",
        "mods_sum_char": "角色 Mod: {n} 个就绪",
        "mods_sum_char_van": "角色: 原版 11 人",
        "mods_sum_stage": "地图 Mod: {n} 张就绪",
        "mods_sum_subs": "订阅 {n} 源",
        "mods_hub_title": "Mods 扩展中心（高清材质 · 角色 Mod · 地图 Mod · 社区订阅）",
        "mods_hub_hdr": "🧩 Mods 扩展中心 · Unified Mods Hub",
        "mods_hub_badge": "高清 {hd_on}/{hd_tot} · 角色 {cm_on}/{cm_tot} · 地图 {sm_on}/{sm_tot} · 订阅 {sub_cnt}",
        "mods_tab_hd": "🎨 高清材质 ({n})",
        "mods_tab_char": "⚔️ 角色 Mod ({n})",
        "mods_tab_stage": "🏯 地图 Mod ({n})",
        "mods_tab_subs": "🌐 订阅源 ({n})",
        "mods_btn_import_any": "+ 本地导入 Mod (.zip / .yyhchar / .yyhstage)",
        "mods_any_dlg_title": "选择本地高清包、角色 Mod 或地图 Mod (.zip / .yyhpack / .yyhchar / .yyhstage)",
        "mods_any_dlg_ft1": "所有支持的 Mod 包 (*.zip;*.yyhpack;*.yyhchar;*.yyhstage)",
        "sm_sub": "🏯 零 ROM 原创地图模组：已启用的 .yyhstage 地图将直接加入主界面「对战场地」下拉栏！在 HD-2D 模式下完整呈现 2048×1024 双层无缝高清画布、GPU 实时天气粒子、自定义循环 WAV 配乐与 68000 WRAM 实时地形机关（绝不覆盖原版 8 场地）。",
        "sm_empty_hint": "尚未安装自定义地图 Mod。\n点击下方【+ 本地导入 Mod】导入社区 .yyhstage，或点击【🏯 地图工坊】一键创作带天气与地形机关的原创战斗舞台！",
        "sm_btn_studio": "🏯 打开地图工坊",
        "sm_btn_folder": "打开地图目录",
        "sm_btn_refresh": "刷新列表",
        "sm_btn_remove": "移出列表",
        "sm_dlg_ft1": "地图工坊 Mod 包 (*.yyhstage;*.zip)",
        "sm_import_ok_title": "地图 Mod 导入成功",
        "sm_import_ok_msg": "已成功导入自定义地图 Mod：\n\n{name}（{kb} KB，{gims} 个地形机关，0 字节原版 ROM）\n\n已加入主界面「对战场地」下拉框并自动选中，点击【▶ 启动实战】即可进入新地图激战！",
        "sm_rm_title": "移出地图 Mod",
        "sm_rm_msg": "确定将地图 Mod「{name}」从已加载列表移出吗？\n\n安全保护：不会永久删除你的 .yyhstage 文件，将自动移至 stage_mods/archived/ 归档备份，随时可重新导入。",
        "mods_hd_disabled_hint": "提示：当前环境未检测到高清渲染核心（yyh_hd.dll），高清扩展包可正常管理，但在启用高清客户端后才会渲染生效。",
        "subs_sub": "🔒 通用空白订阅器（出厂零预设外链）：可粘贴任意社区订阅链接（支持 GameBanana 游戏/分类/Mod 页面链接、标准 feed.json 订阅源或 .zip/.yyhchar 直链），自动拉取列表并安全白名单校验安装（严禁 ROM 与任何可执行文件）。",
        "subs_url_placeholder": "粘贴订阅链接（如 https://gamebanana.com/...、feed.json 或 .zip 直链）",
        "subs_btn_add": "+ 添加并拉取",
        "subs_btn_refresh_all": "🔄 刷新列表",
        "subs_filter_all": "全部订阅 ({n})",
        "subs_empty": "尚未添加任何订阅链接\n\n在上方输入框粘贴社区订阅地址并点击【+ 添加并拉取】，即可直接在此浏览并一键下载安装高清材质包与角色 Mod。\n\n支持的通用链接格式：\n  • 外部 Mod 站链接：游戏主页 / 分类页 / 单 Mod 页面链接（自动解析直链，无需手动翻英文网页）\n  • 标准社区订阅源：任意符合规范的 https://.../feed.json\n  • 压缩包直链：任意 https://.../*.zip / *.yyhpack / *.yyhchar",
        "subs_loading": "正在拉取订阅源列表（{done}/{tot}）...",
        "subs_loaded": "已加载 {cnt} 个可用扩展（来自 {src} 个订阅源）",
        "subs_err_url_title": "订阅链接无效",
        "subs_err_fetch_title": "拉取订阅失败",
        "subs_err_fetch_msg": "无法获取订阅源内容：\n{url}\n\n原因：{exc}",
        "subs_source_err": "拉取失败：{exc}",
        "subs_kind_hd": "高清扩展",
        "subs_kind_char": "角色 Mod",
        "subs_kind_stage": "地图 Mod",
        "subs_kind_auto": "社区 Mod",
        "subs_btn_install": "⬇ 下载并安装",
        "subs_btn_reinstall": "↻ 重新安装",
        "subs_btn_installing": "下载中...",
        "subs_btn_cancel": "取消下载",
        "subs_btn_open_page": "原页",
        "subs_dl_start": "正在连接 {host} 下载「{name}」...",
        "subs_dl_prog": "正在下载「{name}」：{got:.1f} / {tot:.1f} MB ({pct:.0f}%)",
        "subs_dl_prog_unk": "正在下载「{name}」：{got:.1f} MB...",
        "subs_dl_verify": "下载完成，正在执行校验与安全检查...",
        "subs_dl_ok_hd": "✅ 已下载并启用高清扩展包「{name}」（{layers}）！",
        "subs_dl_ok_char": "✅ 已下载并挂载角色 Mod「{name}」（{kb} KB，0 字节原版 ROM），已自动选入 1P！",
        "subs_dl_ok_stage": "✅ 已下载并启用地图 Mod「{name}」（{kb} KB，{gims} 个地形机关），已选入当前对战场地！",
        "subs_dl_err_title": "下载或安装失败",
        "subs_dl_err_msg": "安装「{name}」时出错：\n\n{exc}",
        "subs_rm_confirm_title": "移除订阅源",
        "subs_rm_confirm_msg": "确定移除该订阅链接吗？（已安装到本地的 Mod 不会被删除）\n\n{url}",
        "subs_no_items_in_filter": "当前订阅源下暂无可下载的扩展包（或拉取失败，请检查网络后点「刷新列表」）。",
        "subs_file_label": "文件:",
        "lbl_misc": "常规开关:",
        "chk_sound": "游戏原声",
        "chk_replay": "自动存回放",
        "lbl_entry": "进局方式:",
        "entry_quick": "快捷直进（推荐）",
        "entry_manual": "手动进局（原版菜单）",
        "entry_hint_quick": "说明：自动跳过片头与选人菜单，按上方选好的角色/场地 1 秒直接开打（局中可按 F5 秒重开、F9 随机换将）。",
        "entry_hint_manual": "说明：从 1994 原版标题菜单自由开局（支持连战/练习/2v2/锦标赛/训练），全程保持 L4 高清皮肤并自动用 AI 接管 CPU 席位（顶部有 OSD 提示，F11 随时切原版 CPU，F5 速重开当前局）。",
        "chk_compat": "原版菜单",
        "right1_title": "AI 自动接管与画面标识说明",
        "right2_title": "当前按键速查（键盘 & Xbox/PS 手柄即插即用）",
        "guide_1v1": "• 自动接管：开战后自动进入对局（无需游戏内选人），你操控【1P】，AI 自动接管【2P 对手席】。",
        "guide_2v2": "• 自动接管：你操控【1P】，AI 自动接管【2P 作为你的队友】，共同挑战 2 名最高难度电脑。",
        "guide_1v3_h": "• 自动接管：开局由你亲自操控【1P】一打三；危机时刻随时按【F11】即可让 AI 瞬间接管 1P 救场！",
        "guide_1v3_a": "• 自动接管：AI 自动接管【1P】独战 3 名最高难度电脑；随时按【F11】可切换由你接管 1P！",
        "guide_ai": "• 自动接管：AI 自动同时接管【1P 与 2P】展开巅峰内战；随时按【F11】可接管 1P 亲自下场！",
        "guide_badge": "• 画面版本徽章：战斗画面中，由 AI 接管的角色血条上方会自动显示像素版本号徽章【{badge}】（未标徽章的即真人玩家或游戏原版电脑，方便实战分辨与录屏直播）。",
        "guide_hotkey": "• 随时控制：F1 切换高清/CRT/原版 · F2 泛光 · F3 柔和阴影 · F4 高清HUD · F11 切换AI · F5 重开 · F9 随机换将。",
        "km_header": "【1P 当前按键 — {scheme}】",
        "km_scheme_wasd": "WASD 推荐方案",
        "km_scheme_arrows": "方向键街机方案",
        "km_scheme_custom": "个人自定义方案",
        "km_body": (
            "  移动 / 跳跃 : {up} / {down} / {left} / {right}   (手柄: 十字键 / 左摇杆)\n"
            "  轻攻 / 必杀 : {a:<10s}   (手柄: {pa})\n"
            "  重攻 / 聚气 : {b:<10s}   (手柄: {pb} · 长按聚气)\n"
            "  防御 (长按) : {c:<10s}   (手柄: {pc})\n"
            "  后撤 / 换线 : {xy:<10s}   (手柄: {px} / {py})\n"
            "  前冲 / 暂停 : {zst:<10s}   (手柄: {pz} / {pst})\n"
            "────────────────────────────────────────────────────────\n"
            "  ⚠ 键盘游玩请切换至英文输入法，避免按键被拦截\n"
            "  手柄插上即玩；点左侧【自定义手柄按键】可直接按手柄改键"
        ),
        "status_ready_no_rom": "就绪：请先点击顶部【选择 / 更换 ROM】导入游戏 ROM，再点击左下角【▶ 启动实战】。",
        "status_ready": "AI 引擎与 ROM 均已就绪，点击左下角【▶ 启动实战】即可开战！",
        "status_warming": "界面已就绪，正在后台预热 AI 推理引擎，现在就可以先选阵容...",
        "status_starting": "正在启动游戏与 AI，请稍候...",
        "status_rom_green": "ROM 校验通过：{label}（已永久记住，下次直接开打！）",
        "status_rom_yellow": "已加载其它版本 ROM（黄灯兼容放行，已记住；如遇自动建局异常，可点「⚙ 高级」开启手动进局）",
        "status_engine_fail": "AI 引擎加载失败：{exc}",
        "tip_bottom": "提示：键盘游玩请切换至英文输入法；超必杀条件为血量 ≤ 50%（黄/红血）且灵气攒满（200）。",
        "dlg_rom_title": "选择《幽游白书：魔强统一战》ROM 文件（支持 .md / .bin / .gen / .smd / .zip）",
        "dlg_rom_ft1": "世嘉 MD ROM / 压缩包",
        "dlg_rom_ft2": "所有文件",
        "err_rom_title": "ROM 导入失败",
        "err_rom_msg": "无法识别所选文件：\n\n{exc}",
        "warn_no_rom_title": "请先加载 ROM",
        "warn_no_rom_msg": "请先点击顶部【选择 / 更换 ROM】导入游戏 ROM 文件后再开始对战。",
        "err_no_model_title": "缺少模型文件",
        "err_no_model_msg": "找不到模型文件：\n{path}",
        "info_already_running_title": "提示",
        "info_already_running_msg": "《幽游白书》AI 启动器已在运行中，请查看任务栏窗口。",
        # Keyboard dialog
        "kb_title": "自定义键盘按键",
        "kb_hdr": "自定义 1P 键盘按键",
        "kb_hint": "点击右侧按钮后，直接按下你想绑定的键盘按键即可（按 Esc 取消监听；F5/F9/F10/F11 为系统热键）",
        "kb_wait_btn": "请按键...",
        "kb_wait_hint": "正在等待设置【{label}】— 请直接按下新按键（按 Esc 取消）",
        "kb_cancel_hint": "已取消当前按键监听。",
        "kb_unsup_hint": "按键 {key} 暂不支持绑定（或为系统保留热键），请换一个按键。",
        "kb_dup_hint": "已设为 {nice}（注意：与「{dup}」键位重复，建议改开避免冲突）",
        "kb_ok_hint": "绑定成功：{nice} ({mapped})",
        "kb_preset_wasd": "填入 WASD 预设",
        "kb_preset_arrows": "填入方向键预设",
        "kb_preset_loaded": "已填入「{title}」，点右侧保存即可生效。",
        "btn_save": "保存生效",
        "btn_cancel": "取消",
        # Gamepad dialog
        "pad_title": "自定义手柄按键与实时测试",
        "pad_hdr": "自定义 1P 手柄按键（支持 Xbox / PS / Switch / USB 手柄与街机摇杆）",
        "pad_detecting": "正在检测手柄连接（插上手柄后自动识别，无需重启）...",
        "pad_connected": "已连接：{dev}（可直接按手柄测试与改键）",
        "pad_disconnected": "暂未检测到手柄 — 插上 Xbox / PS / 通用 USB 手柄后自动识别",
        "pad_live_none": "实时按键：无",
        "pad_live_key": "实时按键：{key}",
        "pad_hint": "点击任意动作按钮进入监听状态，然后直接按下手柄对应按键即可完成绑定（按 Esc 取消监听）。",
        "pad_wait_btn": "请按手柄键...",
        "pad_wait_hint": "正在等待设置【{label}】— 请直接按下手柄上的按键 / 十字键 / 扳机（按 Esc 取消）",
        "pad_cancel_hint": "已取消当前手柄按键监听。",
        "pad_dup_hint": "已绑定为【{nice}】（注意：与「{dup}」键位重复，建议改开避免冲突）",
        "pad_ok_hint": "绑定成功：{nice} ({tok})",
        "pad_preset_std": "标准 6 键预设",
        "pad_preset_trg": "扳机防反预设 (LT/RT)",
        "pad_preset_loaded": "已填入「{title}」，点击右侧【保存生效】即可。",
        # Replay Library dialog
        "rep_title": "本地对局回放库（零上传 · 60fps 帧精确复现）",
        "rep_hdr": "本地对局回放库",
        "rep_count": "共 {total} 局（已收藏 {starred} 局）",
        "rep_sub": "所有超过 3 秒的对局均自动保存于本地 replays/（单局约 10–30 KB，100% 本地零上传；自动保留最近 200 局，★ 收藏永不清理）。",
        "rep_col_time": "对局时间",
        "rep_col_mode": "模式",
        "rep_col_matchup": "对阵阵容",
        "rep_col_stage": "场地",
        "rep_col_badge": "AI版本",
        "rep_col_result": "结果",
        "rep_col_dur": "时长",
        "rep_col_size": "体积",
        "rep_empty": "暂无本地回放\n\n完成任意一场对战（或按 F5 / F9 切局、关闭模拟器窗口）后，超过 3 秒的对局会自动记录在这里。",
        "rep_detail_default": "选中任意一条回放，双击或点击下方【▶ 观看回放】即可 60fps 原声重温整局（无需加载 AI 模型，秒开）",
        "rep_detail_empty": "尚未记录本地回放：确认主界面已勾选【自动存回放】，打完一局即可自动入库。",
        "rep_detail_row": "文件：{fname}  ·  帧数：{frames}f  ·  AI决策记录：{decs} 步{style}  ·  ROM CRC：{crc}",
        "rep_detail_style": "  ·  流派 {s}",
        "rep_hint_bar": "回放快捷键：Space 暂停 / 继续  ·  F5 重头再看  ·  F10 显隐底部进度条  |  遇到 AI 漏洞或精彩高光，点【定位文件】直接分享 .yyhrep.gz",
        "rep_btn_watch": "▶ 观看回放",
        "rep_btn_star": "★ 收藏 / 取消",
        "rep_btn_locate": "定位文件",
        "rep_btn_folder": "打开目录",
        "rep_btn_refresh": "刷新",
        "rep_btn_delete": "删除",
        "rep_btn_close": "关闭",
        "rep_sel_prompt": "请先在列表中选择一条对局回放。",
        "rep_busy_title": "正在实战中",
        "rep_busy_msg": "当前正在进行实战对局，请先结束当前对局再观看回放。",
        "rep_norom_msg": "观看回放需要本地 MD ROM，请先在启动器顶部导入 ROM。",
        "rep_crc_title": "ROM 版本不一致提示",
        "rep_crc_msg": "该回放录制于 ROM CRC {rep_crc}，而当前加载的 ROM CRC 为 {cur_crc}。\n\n若两者底层引擎不同，回放可能出现动作偏移；仍要继续观看吗？",
        "rep_playing_status": "正在播放回放：{matchup}（Space 暂停 · F5 重看 · F10 隐藏进度条）",
        "rep_play_err_title": "无法播放回放",
        "rep_play_err_msg": "启动回放播放器失败：\n\n{exc}",
        "rep_del_title": "确认删除回放",
        "rep_del_msg": "确定要永久删除这条本地回放吗？\n\n{matchup}（{ts}）\n{fname}",
        "rep_mode_ai": "AI内战",
        # Live session status
        "sess_init": "正在完成 AI 推理引擎首次初始化，请稍候...",
        "sess_load": "正在载入 AI 模型，请稍候...",
        "sess_bootstrap": "首次使用此 ROM，正在自动生成零延迟开战缓存（约 4 秒，仅需一次）...",
        "sess_launching": "AI（{badge}）已就绪，正在启动游戏窗口...",
        "sess_running": "游戏已启动 — AI（{badge}）已自动接管对应席位，可直接开战！",
        "sess_battle": "对局进行中 — AI（{badge}）实时接管中",
        "sess_reset_saved": "已自动保存本地回放（{fname}）— 按 F5 秒重开，或按 F9 随机换对手",
        "sess_reset": "对局已重置 — 按 F5 秒重开当前阵容，或按 F9 秒随机换对手+换场地",
        "sess_error": "运行出错: {err}",
        "sess_stopped_saved": "对局已结束（已自动保存 {n} 份本地回放，点左下角【对局回放库】可随时观看）",
        "sess_stopped": "对局已结束，可随时调整设置再次开战",
        # Dep check
        "dep_vc_title": "缺少系统运行库（一键自动安装）",
        "dep_vc_msg": "检测到你的 Windows 缺少微软 Visual C++ 2015–2022 (x64) 运行库，模拟器需要它才能启动。\n\n是否立即从微软官网（aka.ms）自动下载、校验官方数字签名并安装？（约 24 MB，无需重启）",
        "dep_vc_installing": "正在从微软官网下载并安装 VC++ x64 运行库，请在系统弹窗点击「是」...",
        "dep_vc_done_title": "安装完成",
        "dep_vc_done_status": "运行库安装完成，现在可以启动实战！",
        "dep_vc_fail_title": "自动安装未完成",
        "dep_vc_fail_msg": "未能完成自动安装：{msg}\n\n你也可以手动搜索下载「Microsoft Visual C++ 2015-2022 Redistributable (x64)」后重新打开本启动器。",
        "dep_net_title": "缺少 .NET Framework 4.8",
        "dep_net_msg": "检测到系统缺少 .NET Framework 4.8，请前往微软官网安装「.NET Framework 4.8 Runtime」后再运行模拟器。",
        "dep_vc_installed_msg": "微软 VC++ x64 运行库安装完成！",
        "dep_vc_canceled_msg": "安装被取消或失败",
        "kb_preset_wasd_name": "WASD 预设",
        "kb_preset_arrows_name": "方向键预设",
        "pad_preset_std_name": "标准 6 键预设",
        "pad_preset_trg_name": "扳机防反预设",
        "rep_err_op_title": "操作失败",
        "rep_err_dir_title": "无法打开文件夹",
        "rep_err_del_title": "删除失败",
        "rep_unknown": "未知",
        "err_startup_title": "启动出错",
        "rom_err_size": "文件大小异常（{n} 字节），不是有效的世嘉 MD ROM 文件。",
        "rom_err_header": "未检测到世嘉 Mega Drive 文件头，请确认选择了《幽游白书：魔强统一战》ROM 文件。",
        "rom_err_notfound": "找不到 ROM 文件：{path}",
        "rom_err_zip": "压缩包内未找到有效的 MD ROM 文件（.md / .bin / .gen / .smd）。",
        "bs_err_missing": "缺少首次初始化脚本：{path}",
        "bs_err_failed": "自动生成开战缓存失败（{st}）。\n若您使用的是特殊改版 ROM，请点击常规开关右侧的「⚙ 高级」开启「手动进局」后再开战！",
    },
    "en": {
        "win_title": f"Yu Yu Hakusho: Makyou Toitsusen — Live AI Launcher v{LAUNCHER_VERSION}",
        "hdr_title": "Yu Yu Hakusho: Makyou Toitsusen — Live AI",
        "hdr_sub": "1994 SEGA MD 4P Fighter  ·  Pure CPU 60fps Stereo",
        "btn_help": "📖 User Guide",
        "btn_help_card": "📖 Full Guide →",
        "btn_update_check": "🔄 Updates",
        "btn_update_new": "⬆ Update v{ver}",
        "status_updated_ok": "✅ Client updated cleanly to v{ver}!",
        "btn_advanced": "⚙ Advanced",
        "pill_manual_on": "⚠ Manual Entry ON",
        "pill_hitbox_on": "🔍 Hitboxes: ON",
        "btn_pick_rom": "Select / Change ROM",
        "rom_missing": "No ROM loaded — click [Select / Change ROM] to pick your copy (.md / .bin / .gen / .smd / .zip, remembered once)",
        "rom_loaded": "ROM Loaded: {label}  [{fname}]",
        "rom_71CEAC6F": "Japan Original (100% Verified · Hall of Fame)",
        "rom_FE3FB8EE": "Brazil Official Sunset Fighters (100% Verified · Combat Parity)",
        "rom_3AFFA6CC": "Simplified Chinese 2002 (100% Native Parity)",
        "rom_other": "Other / Hack ROM (CRC32: {crc} · Compatible)",
        "btn_start": "▶ Start Battle",
        "btn_stop": "■ Stop Match",
        "btn_replays": "Replay Library",
        "bar_hotkeys": "F1 HD/CRT/Raw  |  Alt+Enter Fullscreen  |  F5 Rematch  |  F9 Random  |  F11 Toggle AI",
        "card1_title": "1. Battle Mode",
        "mode_1v1_title": "1v1 Duel (You 1P vs AI 2P)",
        "mode_1v1_desc": "You play 1P while the AI takes over 2P automatically. Plug-and-play keyboard & gamepad.",
        "mode_2v2_title": "2v2 Co-op (You + AI Ally vs 2 Super CPUs)",
        "mode_2v2_desc": "You control 1P and the AI fights alongside you as 2P teammate against two Max-Difficulty CPUs.",
        "mode_1v3_title": "1v3 Watch / Takeover (AI Solo vs 3 Super CPUs)",
        "mode_1v3_desc": "Watch the AI solo 3 Max-Difficulty CPUs as 1P — press F11 anytime to take over or call AI rescue!",
        "mode_ai_vs_ai_title": "1v1 AI Exhibition (AI 1P vs AI 2P)",
        "mode_ai_vs_ai_desc": "Watch 60fps AI vs AI duels across fighting styles — press F11 anytime to jump in as 1P!",
        "chk_1v3_human": "Start 1v3 as Human 1P (press F11 anytime to summon AI rescue)",
        "card2_title": "2. AI Difficulty",
        "preset_v22_master_title": "V3.0 Champion Grandmaster (4f Peak)",
        "preset_v22_master_desc": "Deep in-round 'Three-Strikes' neural adaptation + 0.0 off-lane whiffs & single-lane self-heal + 81–86% Super accuracy (62.7% / +27.6 HP vs V2.8, 8/8 human stress 100%).",
        "preset_v22_pro_title": "V3.0 Champion Pro (8f · Recommended)",
        "preset_v22_pro_desc": "Community clean rules + 8f human-like cadence + 2.0h 24% meta-adapt/zoner/trap distillation (-60% mid-round switch hits, 100% 1L anti-Dimension-Sword).",
        "preset_v22_veteran_title": "V3.0 Champion Veteran (12f)",
        "preset_v22_veteran_desc": "12f natural human neutral timing with in-round adaptation, instant lane rejoin, native dizzy mash & 4-niche variety (63.6% vs V6.4 Clean).",
        "preset_v22_casual_title": "V3.0 Champion Casual (16f)",
        "preset_v22_casual_desc": "Relaxed 16f reaction pace with generous openings while countering projectiles & Dimension Sword at 100% WR (88.6% vs SuperCPU).",
        "preset_pragmatic_title": "Legacy Pragmatic (V3.3)",
        "preset_pragmatic_desc": "Legacy unrestricted bot (uses Dash-B pressure) for A/B comparison against V3.0.",
        "preset_agile_title": "Legacy Agile (V6.4)",
        "preset_agile_desc": "Legacy unrestricted 4-style bot (uses high-frequency Dash-B pressure).",
        "preset_sparring_title": "Legacy Sparring (V2.3)",
        "preset_sparring_desc": "Earlier sparring model with gentle pacing.",
        "chk_single_lane": "Single-Lane Mode (Disable lane swaps for pure 1-lane duels)",
        "lbl_style": "Fight Style:",
        "card3_title": "3. Roster, Stage & Controls",
        "random_char": "Random Fighter",
        "slot_p1_you": "You 1P:",
        "slot_p1_ai": "AI 1P:",
        "slot_p2_ai": "AI 2P:",
        "slot_p2_ally": "AI Ally 2P:",
        "slot_cp1": "CPU 1:",
        "slot_cp2": "CPU 2:",
        "slot_cp3": "CPU 3:",
        "lbl_stage": "Stage:",
        "lbl_scheme": "Key Preset:",
        "scheme_wasd": "WASD",
        "scheme_arrows": "Arrow Keys",
        "scheme_custom": "Custom",
        "btn_kb_cfg": "Keyboard Bindings",
        "btn_pad_cfg": "Gamepad Bindings",
        "lbl_zoom": "Scale:",
        "lbl_render": "HD Engine:",
        "chk_hd": "Built-in Procedural HD-2D (Zero-Asset · F1 Live Compare)",
        "lbl_hd_packs": "HD Packs:",
        "btn_hd_packs": "Manage / Import Packs (.zip)",
        "hdp_pill_proc": "Built-in Procedural HD-2D (0 external packs)",
        "hdp_pill_active": "{n} Mod Pack(s) Active ({layers})",
        "hdp_layer_stages": "Stages {n}/8",
        "hdp_layer_portraits": "Portraits {n}/11",
        "hdp_layer_l4": "L4 Fighters ×{n}",
        "hdp_title": "HD Mod Pack Manager",
        "hdp_hdr": "Modular HD Pack Manager",
        "hdp_count": "Procedural Base + {n}/{tot} Pack(s) Active",
        "hdp_sub": "Built-in engine uses 100% zero-asset Procedural HD-2D by default. Import optional community .zip HD packs below (stack L3 stages/portraits + L4 fighters; any missing asset gracefully falls back to Built-in Procedural HD-2D).",
        "hdp_empty": "No external HD Mod Packs installed yet\n\nRunning on Built-in Zero-Asset Procedural HD-2D (Real-time Anti-Dither xBRZ-4x Stages + Cel-Ink Sprites + Vector HUD).\nClick [+ Import Pack (.zip)] below to load optional L3 Stage/Portrait or L4 Fighter packs.",
        "hdp_btn_import": "+ Import Pack (.zip)",
        "hdp_btn_folder": "Open Packs Folder",
        "hdp_btn_refresh": "Refresh",
        "hdp_btn_remove": "Remove",
        "hdp_btn_close": "Done",
        "mod_status_on": "● Enabled",
        "mod_status_off": "○ Disabled",
        "mod_btn_enable": "▶ Enable",
        "mod_btn_disable": "⏸ Disable",
        "mod_btn_enable_all": "Enable All",
        "mod_btn_disable_all": "Disable All",
        "mod_bar_hd": "{on} / {tot} HD Pack(s) enabled (disabled packs stay on disk for 1-click re-enable)",
        "mod_bar_char": "{on} / {tot} Character Mod(s) enabled (disabled mods stay saved & hidden from roster)",
        "mod_bar_stage": "{on} / {tot} Stage Mod(s) enabled (enabled arenas appear in Stage dropdown with HD layers, weather & gimmicks)",
        "subs_inst_on": "✔ Installed · Enabled",
        "subs_inst_off": "○ Installed · Disabled",
        "hdp_dlg_title": "Select HD Mod Pack Archive (.zip / .yyhpack)",
        "hdp_dlg_ft1": "HD Mod Pack Archive (*.zip;*.yyhpack)",
        "hdp_import_ok_title": "HD Pack Imported",
        "hdp_import_ok_msg": "Imported and enabled HD Mod Pack:\n\n{name} (v{ver})\nContents: {layers}\n\nReady for your next battle or replay!",
        "hdp_import_err_title": "Import Failed",
        "hdp_import_err_msg": "Could not import the selected archive:\n\n{exc}",
        "hdp_rm_title": "Remove HD Mod Pack",
        "hdp_rm_msg": "Remove external HD Mod Pack '{name}'?\nRemoved layers will automatically fall back to Built-in Procedural HD-2D.",
        "hdp_priority": "Priority {p}",
        "lbl_char_mods": "Char Mods:",
        "btn_char_mods": "Manage / Import Char Mod (.yyhchar)",
        "cm_pill_none": "Official 11 Fighters (No Char Mod Active)",
        "cm_pill_active": "Active: {name} (In-RAM Soft-Patch · Zero ROM Edit)",
        "cm_title": "Character Mod Manager (Compliant In-RAM Loader)",
        "cm_hdr": "Community Character Mods (.yyhchar)",
        "cm_sub": "Compliant Dynamic Expansion Mode: ALL installed .yyhchar Character Mods appear directly in every 1P/2P/3P/4P fighter dropdown! At match start, Mods dynamically borrow unused slots in volatile RAM (up to 4MB / 4 simultaneous Mods) without EVER displacing Yusuke or any of the 11 official fighters.",
        "cm_vanilla": "Official 11 Fighters (Disable Character Mod)",
        "cm_empty_hint": "No Character Mods installed yet. Click [+ Import Char Mod (.yyhchar)] or [Open Character Studio] below!",
        "cm_btn_import": "+ Import Char Mod (.yyhchar)",
        "cm_btn_studio": "Open Character Studio",
        "cm_btn_folder": "Open Mods Folder",
        "cm_btn_refresh": "Refresh",
        "cm_btn_remove": "Unload",
        "cm_btn_close": "Done",
        "cm_dlg_title": "Select Character Mod Package (.yyhchar)",
        "cm_dlg_ft1": "Character Mod Archive (*.yyhchar;*.zip)",
        "cm_import_ok_title": "Character Mod Imported",
        "cm_import_ok_msg": "Imported Character Mod:\n\n{name} ({kb} KB, 0 ROM bytes)\n\nAdded to all 1P/2P/3P/4P fighter dropdowns and selected '★ {name} [Mod]' for 1P (all 11 official fighters including Yusuke remain intact!). Click [Start Battle] to play!",
        "cm_import_err_title": "Character Mod Import Failed",
        "cm_import_err_msg": "Could not import the selected Mod:\n\n{exc}",
        "cm_rm_title": "Unload Character Mod",
        "cm_rm_msg": "Remove '{name}' from the active Mod list?\n\nYour .yyhchar file will NOT be permanently deleted — it will be safely archived to char_mods/archived/ so you can re-import it anytime.",
        "cm_unverified_rom_title": "Verified Official ROM Required",
        "cm_unverified_rom_msg": "A Character Mod is selected in this match, but the chosen ROM is not a verified Official ROM.\n\nFor compliance, Character Mods only soft-patch verified Official ROMs (Japan 71CEAC6F / Brazil FE3FB8EE / Verified CN 3AFFA6CC) strictly in memory. Please switch to a verified Official ROM or pick official fighters.",
        "lbl_mods_hub": "Mods Hub:",
        "btn_mods_hub": "🧩 Mods Hub (HD / Fighters / Stages / Feeds)",
        "mods_sum_vanilla": "Clean Default (Procedural HD-2D · 11 Fighters · 8 Stages)",
        "mods_sum_hd": "HD {n} Pack(s) ({layers})",
        "mods_sum_hd_proc": "HD: Procedural",
        "mods_sum_char": "Fighters: +{n} Mod(s)",
        "mods_sum_char_van": "Fighters: Official 11",
        "mods_sum_stage": "Stages: +{n} Mod(s)",
        "mods_sum_subs": "{n} Feed(s)",
        "mods_hub_title": "Unified Mods Hub (HD Packs · Character Mods · Stage Mods · Feeds)",
        "mods_hub_hdr": "🧩 Unified Mods Hub · HD / Fighters / Stages / Feeds",
        "mods_hub_badge": "HD {hd_on}/{hd_tot} · Fighters {cm_on}/{cm_tot} · Stages {sm_on}/{sm_tot} · Feeds {sub_cnt}",
        "mods_tab_hd": "🎨 HD Packs ({n})",
        "mods_tab_char": "⚔️ Character Mods ({n})",
        "mods_tab_stage": "🏯 Stage Mods ({n})",
        "mods_tab_subs": "🌐 Feeds ({n})",
        "mods_btn_import_any": "+ Import Local Mod (.zip / .yyhchar / .yyhstage)",
        "mods_any_dlg_title": "Select Local HD Pack, Character Mod, or Stage Mod (.zip / .yyhpack / .yyhchar / .yyhstage)",
        "mods_any_dlg_ft1": "All Supported Mod Archives (*.zip;*.yyhpack;*.yyhchar;*.yyhstage)",
        "sm_sub": "Zero-ROM Custom Stage Mods: ALL enabled .yyhstage arenas appear directly in the main Stage selector! In HD-2D mode, custom stages render 2048x1024 dual-plane seamless art, real-time GPU weather, optional looping WAV BGM, and live 68000 WRAM terrain gimmicks without replacing the 8 official stages.",
        "sm_empty_hint": "No custom Stage Mods installed yet.\nClick [+ Import Local Mod] to load a .yyhstage package, or launch [🏯 Open Stage Studio] to craft your own arena with weather & terrain gimmicks!",
        "sm_btn_studio": "🏯 Open Stage Studio",
        "sm_btn_folder": "Open Stages Folder",
        "sm_btn_refresh": "Refresh",
        "sm_btn_remove": "Unload",
        "sm_dlg_ft1": "Stage Mod Archive (*.yyhstage;*.zip)",
        "sm_import_ok_title": "Stage Mod Imported",
        "sm_import_ok_msg": "Imported custom Stage Mod:\n\n{name} ({kb} KB, {gims} gimmick(s), 0 ROM bytes)\n\nAdded to the main Stage selector and selected automatically. Click [Start Battle] to play!",
        "sm_rm_title": "Unload Stage Mod",
        "sm_rm_msg": "Remove Stage Mod '{name}' from the active list?\n\nYour .yyhstage file will NOT be permanently deleted — it will be safely archived to stage_mods/archived/ so you can re-import it anytime.",
        "mods_hd_disabled_hint": "Note: HD renderer core (yyh_hd.dll) is not present in this build; HD packs can still be managed and will activate once the HD client is available.",
        "subs_sub": "Neutral Empty-Shell Feed Client (zero preloaded links): paste any user-chosen subscription URL (GameBanana game/category/mod page, standard feed.json, or direct .zip/.yyhchar URL) to browse and safely install with strict whitelist validation (ROMs & executables are blocked).",
        "subs_url_placeholder": "Paste subscription URL (e.g. https://gamebanana.com/..., feed.json, or .zip)",
        "subs_btn_add": "+ Add & Fetch",
        "subs_btn_refresh_all": "🔄 Refresh Feeds",
        "subs_filter_all": "All Feeds ({n})",
        "subs_empty": "No subscription links added yet.\n\nPaste a community feed or mod URL above and click [+ Add & Fetch] to browse and install HD Packs or Character Mods in one click.\n\nSupported generic URL formats:\n  • Mod hosting pages: GameBanana game / category / single mod URLs (direct download via public API)\n  • Standard JSON feed: any https://.../feed.json following the open schema\n  • Direct archive link: any https://.../*.zip / *.yyhpack / *.yyhchar",
        "subs_loading": "Fetching subscription feeds ({done}/{tot})...",
        "subs_loaded": "Loaded {cnt} item(s) across {src} subscription(s)",
        "subs_err_url_title": "Invalid Subscription URL",
        "subs_err_fetch_title": "Feed Fetch Failed",
        "subs_err_fetch_msg": "Could not load subscription URL:\n{url}\n\nReason: {exc}",
        "subs_source_err": "Fetch failed: {exc}",
        "subs_kind_hd": "HD Pack",
        "subs_kind_char": "Char Mod",
        "subs_kind_stage": "Stage Mod",
        "subs_kind_auto": "Community Mod",
        "subs_btn_install": "⬇ Download & Install",
        "subs_btn_reinstall": "↻ Reinstall",
        "subs_btn_installing": "Downloading...",
        "subs_btn_cancel": "Cancel",
        "subs_btn_open_page": "Web",
        "subs_dl_start": "Connecting to {host} for '{name}'...",
        "subs_dl_prog": "Downloading '{name}': {got:.1f} / {tot:.1f} MB ({pct:.0f}%)",
        "subs_dl_prog_unk": "Downloading '{name}': {got:.1f} MB...",
        "subs_dl_verify": "Download complete — verifying checksum & security rules...",
        "subs_dl_ok_hd": "✅ Installed & enabled HD Pack '{name}' ({layers})!",
        "subs_dl_ok_char": "✅ Installed & mounted Character Mod '{name}' ({kb} KB, 0 ROM bytes) on 1P!",
        "subs_dl_ok_stage": "✅ Installed & enabled Stage Mod '{name}' ({kb} KB, {gims} gimmicks) and selected it for battle!",
        "subs_dl_err_title": "Download / Install Failed",
        "subs_dl_err_msg": "Could not install '{name}':\n\n{exc}",
        "subs_rm_confirm_title": "Remove Subscription",
        "subs_rm_confirm_msg": "Remove this subscription URL? (Locally installed mods will be kept.)\n\n{url}",
        "subs_no_items_in_filter": "No downloadable mods found in this subscription (or fetch failed — check connection and click Refresh).",
        "subs_file_label": "File:",
        "lbl_misc": "General:",
        "chk_sound": "Game Audio",
        "chk_replay": "Auto-Save Replays",
        "lbl_entry": "Match Entry:",
        "entry_quick": "Quick Launch (Recommended)",
        "entry_manual": "Manual Entry (Original Menus)",
        "entry_hint_quick": "Skips intro & select menus and jumps straight into battle with your chosen roster/stage in ~1s (F5 Rematch / F9 Random).",
        "entry_hint_manual": "Boots from the original title screen so you navigate menus & pick fighters in-game (above dropdowns are skipped); AI takes over automatically once battle starts. Best for ROM hacks or full menu flow.",
        "chk_compat": "Vanilla Menu",
        "right1_title": "AI Auto-Takeover & HUD Badge Guide",
        "right2_title": "Active Controls (Keyboard & Xbox/PS Gamepad Ready)",
        "guide_1v1": "• Auto-Takeover: Skips menus into battle in 0.3s. You control [1P] and AI takes over [2P].",
        "guide_2v2": "• Auto-Takeover: You control [1P] and AI fights as your [2P Teammate] vs two Super CPUs.",
        "guide_1v3_h": "• Auto-Takeover: You start 1v3 as [1P]. Press [F11] anytime for instant AI takeover rescue!",
        "guide_1v3_a": "• Auto-Takeover: AI solos 3 Super CPUs as [1P]. Press [F11] anytime to jump in as 1P!",
        "guide_ai": "• Auto-Takeover: AI controls both [1P & 2P] in a 60fps exhibition. Press [F11] to take over 1P!",
        "guide_badge": "• HUD Version Badge: Every AI-controlled fighter shows a pixel badge [{badge}] above their HP bar (unbadged = Human or 1994 ROM CPU).",
        "guide_hotkey": "• Live Hotkeys: F1 HD-2D/CRT/Raw · F2 Bloom · F3 Shadows · F4 HD HUD · F11 Toggle AI · F5 Rematch · F9 Random.",
        "km_header": "[1P Active Controls — {scheme}]",
        "km_scheme_wasd": "WASD Preset",
        "km_scheme_arrows": "Arrow Keys Preset",
        "km_scheme_custom": "Custom Bindings",
        "km_body": (
            "  Move / Jump  : {up} / {down} / {left} / {right}   (Pad: D-Pad / L-Stick)\n"
            "  Light/Spec A : {a:<10s}   (Pad: {pa})\n"
            "  Heavy/Chrg B : {b:<10s}   (Pad: {pb} · Hold=Charge)\n"
            "  Guard (Hold) : {c:<10s}   (Pad: {pc})\n"
            "  Back / Lane  : {xy:<10s}   (Pad: {px} / {py})\n"
            "  Dash / Pause : {zst:<10s}   (Pad: {pz} / {pst})\n"
            "──────────────────────────────────────────────────────────\n"
            "  Tip: Use English keyboard layout while playing.\n"
            "  Gamepads work plug-and-play; click [Gamepad Bindings] to remap."
        ),
        "status_ready_no_rom": "Ready: Click [Select / Change ROM] above to load your ROM, then hit [▶ Start Battle].",
        "status_ready": "AI engine & ROM ready! Click [▶ Start Battle] below to fight at 60fps.",
        "status_warming": "Launcher ready — warming up ONNX inference engine in background...",
        "status_starting": "Launching game & AI engine, please wait...",
        "status_rom_green": "ROM Verified: {label} (Remembered permanently!)",
        "status_rom_yellow": "Loaded compatible ROM (Yellow tier; click [⚙ Advanced] → Manual Entry if intro menus differ).",
        "status_engine_fail": "AI engine failed to load: {exc}",
        "tip_bottom": "Tip: Supers require HP ≤ 50% (yellow/red) and full Spirit (200) — except Sensui (50 Spirit).",
        "dlg_rom_title": "Select Yu Yu Hakusho: Makyou Toitsusen ROM (.md / .bin / .gen / .smd / .zip)",
        "dlg_rom_ft1": "SEGA Mega Drive ROM / ZIP",
        "dlg_rom_ft2": "All Files",
        "err_rom_title": "ROM Import Failed",
        "err_rom_msg": "Could not validate the selected ROM file:\n\n{exc}",
        "warn_no_rom_title": "ROM Required",
        "warn_no_rom_msg": "Please click [Select / Change ROM] at the top to load your Mega Drive ROM first.",
        "err_no_model_title": "Missing Model File",
        "err_no_model_msg": "Model file not found:\n{path}",
        "info_already_running_title": "Already Running",
        "info_already_running_msg": "YYH-AI Launcher is already running — check your taskbar.",
        # Keyboard dialog
        "kb_title": "Customize Keyboard Bindings",
        "kb_hdr": "Customize 1P Keyboard Controls",
        "kb_hint": "Click a button below, then press the new key to bind (Esc cancels; F5/F9/F10/F11 are reserved hotkeys).",
        "kb_wait_btn": "Press key...",
        "kb_wait_hint": "Listening for [{label}] — press any key now (Esc to cancel)",
        "kb_cancel_hint": "Key binding canceled.",
        "kb_unsup_hint": "Key '{key}' is reserved or unsupported. Please choose another key.",
        "kb_dup_hint": "Bound to {nice} (Warning: duplicates '{dup}' — consider changing one).",
        "kb_ok_hint": "Bound cleanly: {nice} ({mapped})",
        "kb_preset_wasd": "Load WASD Preset",
        "kb_preset_arrows": "Load Arrows Preset",
        "kb_preset_loaded": "Loaded '{title}' — click Save to apply.",
        "btn_save": "Save",
        "btn_cancel": "Cancel",
        # Gamepad dialog
        "pad_title": "Gamepad Bindings & Live Tester",
        "pad_hdr": "Customize 1P Gamepad (Xbox / PS / Switch / USB & Arcade Sticks)",
        "pad_detecting": "Detecting controllers (plug in anytime — hot-plug supported)...",
        "pad_connected": "Connected: {dev} (Press any button to test or bind)",
        "pad_disconnected": "No controller detected — plug in an Xbox / PS / USB gamepad",
        "pad_live_none": "Live Input: None",
        "pad_live_key": "Live Input: {key}",
        "pad_hint": "Click any action button, then press the desired button / D-Pad / trigger on your controller (Esc cancels).",
        "pad_wait_btn": "Press pad...",
        "pad_wait_hint": "Listening for [{label}] — press a gamepad button, D-Pad, or trigger (Esc to cancel)",
        "pad_cancel_hint": "Gamepad binding canceled.",
        "pad_dup_hint": "Bound to [{nice}] (Warning: duplicates '{dup}' — consider changing one).",
        "pad_ok_hint": "Bound cleanly: {nice} ({tok})",
        "pad_preset_std": "Standard 6-Button",
        "pad_preset_trg": "Trigger Dash/Lane (LT/RT)",
        "pad_preset_loaded": "Loaded '{title}' — click Save to apply.",
        # Replay Library dialog
        "rep_title": "Local Replay Library (Zero Upload · Bit-Exact 60fps)",
        "rep_hdr": "Local Replay Library",
        "rep_count": "{total} Replays ({starred} Starred)",
        "rep_sub": "Matches over 3s auto-save locally to replays/ (~13–35 KB each, 100% offline/zero telemetry; keeps latest 200, ★ Starred kept forever).",
        "rep_col_time": "Timestamp",
        "rep_col_mode": "Mode",
        "rep_col_matchup": "Matchup",
        "rep_col_stage": "Stage",
        "rep_col_badge": "AI",
        "rep_col_result": "Result",
        "rep_col_dur": "Length",
        "rep_col_size": "Size",
        "rep_empty": "No local replays yet\n\nFinish any match (or press F5/F9 to rematch, or close the emulator) and fights over 3s appear here automatically.",
        "rep_detail_default": "Double-click any replay or click [▶ Watch Replay] for instant 60fps stereo playback (zero AI load!).",
        "rep_detail_empty": "No replays recorded yet: keep [Auto-Replay] checked and play a match!",
        "rep_detail_row": "File: {fname}  ·  Frames: {frames}f  ·  AI Steps: {decs}{style}  ·  ROM CRC: {crc}",
        "rep_detail_style": "  ·  Style {s}",
        "rep_hint_bar": "Replay Keys: Space Pause/Resume · F5 Restart · F10 Hide Bar  |  Found a bug or highlight? Click [Locate File] to share .yyhrep.gz!",
        "rep_btn_watch": "▶ Watch Replay",
        "rep_btn_star": "★ Star / Unstar",
        "rep_btn_locate": "Locate File",
        "rep_btn_folder": "Open Folder",
        "rep_btn_refresh": "Refresh",
        "rep_btn_delete": "Delete",
        "rep_btn_close": "Close",
        "rep_sel_prompt": "Please select a replay from the list first.",
        "rep_busy_title": "Match In Progress",
        "rep_busy_msg": "Please stop the active live match before watching a replay.",
        "rep_norom_msg": "Watching replays requires a local MD ROM. Please select your ROM at the top first.",
        "rep_crc_title": "ROM Version Mismatch",
        "rep_crc_msg": "This replay was recorded on ROM CRC {rep_crc}, while your active ROM is {cur_crc}.\n\nPlayback may desync if the underlying combat code differs. Watch anyway?",
        "rep_playing_status": "Playing replay: {matchup} (Space Pause · F5 Restart · F10 Hide OSD)",
        "rep_play_err_title": "Replay Launch Failed",
        "rep_play_err_msg": "Could not start Replay Viewer:\n\n{exc}",
        "rep_del_title": "Confirm Delete",
        "rep_del_msg": "Permanently delete this local replay?\n\n{matchup} ({ts})\n{fname}",
        "rep_mode_ai": "AI Mirror",
        # Live session status
        "sess_init": "Initializing AI inference engine, please wait...",
        "sess_load": "Loading AI model weights...",
        "sess_bootstrap": "First run with this ROM: generating instant-entry cache (~4s, one-time)...",
        "sess_launching": "AI ({badge}) ready — launching emulator window...",
        "sess_running": "Game launched — AI ({badge}) auto-engaged. Ready to fight!",
        "sess_battle": "In Battle — AI ({badge}) live at 60fps",
        "sess_reset_saved": "Replay saved ({fname}) — F5 Instant Rematch or F9 Random Opponent",
        "sess_reset": "Match reset — press F5 for Instant Rematch or F9 for Random Opponent",
        "sess_error": "Error: {err}",
        "sess_stopped_saved": "Session ended ({n} local replay(s) saved — click [Replay Library] to rewatch!)",
        "sess_stopped": "Session ended — adjust settings and hit Start Battle anytime.",
        # Dep check
        "dep_vc_title": "Missing Microsoft VC++ Runtime (1-Click Install)",
        "dep_vc_msg": "BizHawk requires Microsoft Visual C++ 2015–2022 Redistributable (x64).\n\nDownload, verify Microsoft signature from aka.ms, and install automatically? (~24 MB, no reboot)",
        "dep_vc_installing": "Downloading & installing Microsoft VC++ x64 Runtime (click Yes on UAC prompt)...",
        "dep_vc_done_title": "Install Complete",
        "dep_vc_done_status": "Microsoft VC++ Runtime installed — ready to play!",
        "dep_vc_fail_title": "Auto-Install Incomplete",
        "dep_vc_fail_msg": "Auto-install did not finish: {msg}\n\nPlease install 'Microsoft Visual C++ 2015-2022 Redistributable (x64)' manually and relaunch.",
        "dep_net_title": "Missing .NET Framework 4.8",
        "dep_net_msg": "BizHawk requires Microsoft .NET Framework 4.8 Runtime. Please install it from Microsoft and relaunch.",
        "dep_vc_installed_msg": "Microsoft VC++ x64 Runtime installed successfully!",
        "dep_vc_canceled_msg": "Installation canceled or failed",
        "kb_preset_wasd_name": "WASD Preset",
        "kb_preset_arrows_name": "Arrow Keys Preset",
        "pad_preset_std_name": "Standard 6-Button Preset",
        "pad_preset_trg_name": "Trigger Dash/Lane Preset",
        "rep_err_op_title": "Action Failed",
        "rep_err_dir_title": "Cannot Open Folder",
        "rep_err_del_title": "Delete Failed",
        "rep_unknown": "Unknown",
        "err_startup_title": "Launcher Error",
        "rom_err_size": "Unexpected file size ({n} bytes) — not a valid SEGA Mega Drive ROM.",
        "rom_err_header": "SEGA Mega Drive header not found. Please select a valid Yu Yu Hakusho: Makyou Toitsusen ROM.",
        "rom_err_notfound": "ROM file not found: {path}",
        "rom_err_zip": "No valid Mega Drive ROM (.md / .bin / .gen / .smd) found inside the ZIP archive.",
        "bs_err_missing": "Missing first-run bootstrap script: {path}",
        "bs_err_failed": "Auto-generating instant-entry cache failed ({st}).\nIf using a ROM hack, click [⚙ Advanced] on the General row to enable Manual Entry before starting!",
    },
}


def tr(lang: str, key: str, **kw: Any) -> str:
    tbl = I18N.get(lang, I18N["en"])
    raw = tbl.get(key, I18N["en"].get(key, I18N["zh"].get(key, key)))
    return raw.format(**kw) if kw else raw


def get_rom_label(info: dict[str, Any], lang: str) -> str:
    crc = str(info.get("crc32", "")).upper()
    if crc in ("71CEAC6F", "FE3FB8EE", "3AFFA6CC"):
        return tr(lang, f"rom_{crc}")
    return tr(lang, "rom_other", crc=crc)


def get_stage_list(lang: str) -> tuple[tuple[int, str], ...]:
    return STAGE_INFO_EN if lang == "en" else STAGE_INFO


def get_style_list(lang: str) -> tuple[tuple[int, str, str], ...]:
    return STYLE_INFO_EN if lang == "en" else STYLE_INFO


def get_char_name(char_id: int, lang: str) -> str:
    pair = CHAR_INFO.get(int(char_id))
    if not pair:
        return f"#{char_id}"
    return pair[1] if lang == "en" else pair[0]


def get_kb_action_label(short_key: str, default_cn: str, lang: str) -> str:
    return KB_ACTION_LABELS_EN.get(short_key, default_cn) if lang == "en" else default_cn


def _format_matchup_from_slots(
    mode: str,
    slots: list[int],
    teams: list[int] | None,
    nm: Callable[[int], str],
) -> str:
    s = [int(x) for x in (list(slots)[:4] + [0, 0, 0, 0])[:4]]
    t = [int(x) for x in (list(teams)[:4] + [0, 0, 0, 0])[:4]] if isinstance(teams, list) and len(teams) >= 2 else None
    if mode in ("1v1", "ai_vs_ai"):
        opp = s[3] if s[3] > 0 else next((x for x in s[1:] if x > 0), 0)
        return f"{nm(s[0])} vs {nm(opp)}"
    if mode == "2v2":
        if t and t[0] > 0:
            t1 = [nm(s[i]) for i in range(4) if s[i] > 0 and t[i] == t[0]]
            t2 = [nm(s[i]) for i in range(4) if s[i] > 0 and t[i] != t[0]]
            if t1 and t2:
                return f"{'+'.join(t1)} vs {'+'.join(t2)}"
        return f"{nm(s[0])}+{nm(s[3])} vs {nm(s[1])}+{nm(s[2])}"
    if mode in ("1v3", "1v2"):
        foes = [nm(x) for x in s[1:] if x > 0]
        return f"{nm(s[0])} vs {'/'.join(foes)}" if foes else nm(s[0])
    active = [nm(x) for x in s if x > 0]
    if mode in ("ffa", "4p", "3p"):
        return " vs ".join(active) if active else f"{nm(s[0])} vs {nm(s[3])}"
    return " / ".join(active) if active else f"{nm(s[0])} vs {nm(s[3])}"


def format_replay_localized(item: dict[str, Any], lang: str) -> tuple[str, str, str, str]:
    """Return localized (mode_str, matchup_str, stage_str, result_str) for any .yyhrep.gz entry."""
    mode = str(item.get("mode", "1v1"))
    if mode == "ai_vs_ai":
        mode_s = tr(lang, "rep_mode_ai")
    elif mode in ("4p", "ffa"):
        mode_s = "4P FFA" if lang == "en" else "4人混战"
    elif mode == "3p":
        mode_s = "3P FFA" if lang == "en" else "3人混战"
    else:
        mode_s = mode

    # Dynamic matchup formatting from saved slots & teams so replays render cleanly in any UI language!
    slots = item.get("slots")
    if isinstance(slots, list) and len(slots) >= 4 and any(slots):
        nm = lambda idx: (_rom_idx_en_name(idx) if lang == "en" else _rom_idx_cn_name(idx))
        matchup_s = _format_matchup_from_slots(mode, slots, item.get("teams"), nm)
    else:
        matchup_s = str(item.get("matchup_cn", ""))

    st_id = item.get("stage")
    if isinstance(st_id, int):
        st_map = {sid: name for sid, name in get_stage_list(lang) if sid >= 0}
        stage_s = st_map.get(st_id, str(item.get("stage_name", "")))
    else:
        stage_s = str(item.get("stage_name", ""))

    raw_res = str(item.get("result", ""))
    if lang == "en":
        res_s = {
            "1P胜": "P1 Win",
            "2P胜": "P2 Win",
            "3P胜": "P3 Win",
            "4P胜": "P4 Win",
            "我方胜": "Victory",
            "敌方胜": "Defeat",
            "平局": "Draw",
            "未完": "Partial",
        }.get(raw_res, raw_res)
    else:
        res_s = raw_res
    return mode_s, matchup_s, stage_s, res_s


@dataclass(frozen=True)
class DifficultyPreset:
    key: str
    title: str
    desc: str
    ckpt_rel: str
    temperature: float
    human_pause: float
    hud_tag: str
    duel_ckpt_rel: str | None = None
    duel_fallback_ckpt_rel: str | None = None
    duel_hud_tag: str | None = None
    onnx_rel: str | None = None
    duel_onnx_rel: str | None = None
    supports_styles: bool = False
    decision_freq: int = 4
    clean_rules: bool = False

    def resolve_ckpt_and_tag(self, mode: str) -> tuple[Path, str]:
        if mode in ("1v1", "ai_vs_ai"):
            if self.duel_onnx_rel:
                op = ROOT / self.duel_onnx_rel
                if op.exists():
                    return op, (self.duel_hud_tag or self.hud_tag)
            if self.duel_ckpt_rel:
                dp = ROOT / self.duel_ckpt_rel
                if dp.exists():
                    return dp, (self.duel_hud_tag or self.hud_tag)
            if self.duel_fallback_ckpt_rel:
                fp = ROOT / self.duel_fallback_ckpt_rel
                if fp.exists():
                    return fp, (self.duel_hud_tag or self.hud_tag)
        if self.onnx_rel:
            op = ROOT / self.onnx_rel
            if op.exists():
                return op, self.hud_tag
        return ROOT / self.ckpt_rel, self.hud_tag


PRESETS: tuple[DifficultyPreset, ...] = (
    DifficultyPreset(
        key="v22_master",
        title="V3.0 旗舰宗师 · 4f 巅峰",
        desc="单局「事不过三」深度自适应 + 错线 0 空挥秒归位 + 单线自愈 + 超杀命中 81–86% + 4帧巅峰立回。",
        ckpt_rel="logs/v50-1v3-20261128/v50_1v3_mac_best.pt",
        duel_ckpt_rel="models/v30_final/v30final_4tier.pt",
        duel_fallback_ckpt_rel="models/v30_final/v30final_champion_6h5_final.pt",
        onnx_rel="models/v50_crowd.onnx",
        duel_onnx_rel="models/v30_duel.onnx",
        temperature=0.35,
        human_pause=0.0,
        hud_tag="V5.0",
        duel_hud_tag="V3.0",
        supports_styles=True,
        decision_freq=4,
        clean_rules=True,
    ),
    DifficultyPreset(
        key="v22_pro",
        title="V3.0 旗舰高手 · 8f（推荐试打）",
        desc="社区纯净规范 + 8帧拟人立回 + 2.0h 24% 单局自适应/弹幕/陷阱深度蒸馏 + 单线自愈 + 涌现4分身。",
        ckpt_rel="logs/v50-1v3-20261128/v50_1v3_mac_best.pt",
        duel_ckpt_rel="models/v30_final/v30final_4tier.pt",
        duel_fallback_ckpt_rel="models/v30_final/v30final_champion_6h5_final.pt",
        onnx_rel="models/v50_crowd.onnx",
        duel_onnx_rel="models/v30_duel.onnx",
        temperature=0.35,
        human_pause=0.0,
        hud_tag="V5.0",
        duel_hud_tag="V3.0",
        supports_styles=True,
        decision_freq=8,
        clean_rules=True,
    ),
    DifficultyPreset(
        key="v22_veteran",
        title="V3.0 旗舰进阶 · 12f",
        desc="12帧常规人类反应节奏，完整保留单局在线自适应、错线秒归位、原生黄星摇醒与涌现4分身。",
        ckpt_rel="logs/v50-1v3-20261128/v50_1v3_mac_best.pt",
        duel_ckpt_rel="models/v30_final/v30final_4tier.pt",
        duel_fallback_ckpt_rel="models/v30_final/v30final_champion_6h5_final.pt",
        onnx_rel="models/v50_crowd.onnx",
        duel_onnx_rel="models/v30_duel.onnx",
        temperature=0.38,
        human_pause=0.0,
        hud_tag="V5.0",
        duel_hud_tag="V3.0",
        supports_styles=True,
        decision_freq=12,
        clean_rules=True,
    ),
    DifficultyPreset(
        key="v22_casual",
        title="V3.0 旗舰休闲 · 16f",
        desc="16帧宽松反应节奏，留有充足破防空间，具备单局适应、错线秒归位与 100% 抗远程/凌空刃。",
        ckpt_rel="logs/v50-1v3-20261128/v50_1v3_mac_best.pt",
        duel_ckpt_rel="models/v30_final/v30final_4tier.pt",
        duel_fallback_ckpt_rel="models/v30_final/v30final_champion_6h5_final.pt",
        onnx_rel="models/v50_crowd.onnx",
        duel_onnx_rel="models/v30_duel.onnx",
        temperature=0.40,
        human_pause=0.0,
        hud_tag="V5.0",
        duel_hud_tag="V3.0",
        supports_styles=True,
        decision_freq=16,
        clean_rules=True,
    ),
    DifficultyPreset(
        key="pragmatic",
        title="旧版功利派 (V3.3)",
        desc="以极限胜率为唯一目标，防反严密、压制不留情面，发挥当前最高实战强度。",
        ckpt_rel="logs/v50-1v3-20261128/v50_1v3_mac_best.pt",
        duel_ckpt_rel="logs/v33-1v1-20261124/v33_antiloop_mac_3h_final.pt",
        onnx_rel="models/v50_crowd.onnx",
        duel_onnx_rel="models/v33_duel.onnx",
        temperature=0.25,
        human_pause=0.0,
        hud_tag="V5.0",
        duel_hud_tag="V3.3",
        supports_styles=False,
    ),
    DifficultyPreset(
        key="agile",
        title="旧版灵活派 (V6.4)",
        desc="招式灵动、连招与必杀更富变化，单挑支持切换 4 种格斗流派，贴近人类高手博弈手感。",
        ckpt_rel="logs/v50-1v3-20261128/v50_1v3_mac_best.pt",
        duel_ckpt_rel="logs/v64-mastery-20261127/v64_mastery_mac_overnight_final.pt",
        onnx_rel="models/v50_crowd.onnx",
        duel_onnx_rel="models/v64_styles.onnx",
        temperature=0.40,
        human_pause=0.0,
        hud_tag="V5.0",
        duel_hud_tag="V6.4",
        supports_styles=True,
    ),
    DifficultyPreset(
        key="sparring",
        title="旧版陪练 (V2.3)",
        desc="基本功扎实但节奏更温和，留有博弈与喘息空间，适合热身与练习连段。",
        ckpt_rel="logs/v23-20261120/v23_final.pt",
        onnx_rel="models/v23_sparring.onnx",
        temperature=0.45,
        human_pause=0.18,
        hud_tag="V2.3",
        supports_styles=False,
    ),
)
PRESET_MAP: dict[str, DifficultyPreset] = {p.key: p for p in PRESETS}
# CLI backward-compatible aliases
PRESET_ALIASES: dict[str, str] = {
    "v30_master": "v22_master",
    "v30_pro": "v22_pro",
    "v30_veteran": "v22_veteran",
    "v30_casual": "v22_casual",
    "v28_master": "v22_master",
    "v28_pro": "v22_pro",
    "v28_veteran": "v22_veteran",
    "v28_casual": "v22_casual",
    "v27_master": "v22_master",
    "v27_pro": "v22_pro",
    "v27_veteran": "v22_veteran",
    "v27_casual": "v22_casual",
    "v26_master": "v22_master",
    "v26_pro": "v22_pro",
    "v26_veteran": "v22_veteran",
    "v26_casual": "v22_casual",
    "v25_master": "v22_master",
    "v25_pro": "v22_pro",
    "v25_veteran": "v22_veteran",
    "v25_casual": "v22_casual",
    "v24_master": "v22_master",
    "v24_pro": "v22_pro",
    "v24_veteran": "v22_veteran",
    "v24_casual": "v22_casual",
    "v23_master": "v22_master",
    "v23_pro": "v22_pro",
    "v23_veteran": "v22_veteran",
    "v23_casual": "v22_casual",
    "grandmaster": "pragmatic",
    "style_league": "agile",
    "master": "agile",
}

MODES: tuple[tuple[str, str, str], ...] = (
    ("1v1", "1v1 人机单挑（你 1P vs AI 2P）", "你操控 1P，AI 自动接管 2P 与你单挑对决！支持键盘与手柄即插即用。"),
    ("2v2", "2v2 组队开黑（你 + AI 队友 vs 双最高难度电脑）", "你操控 1P，AI 自动接管 2P 作为你的队友并肩作战，挑战双最高难度电脑。"),
    ("1v3", "1v3 观战 / 随时接管（AI 独战 3 最高难度电脑）", "AI 自动接管 1P 一打三最高难度电脑，随时按 F11 可接管 1P 亲自下场或呼叫救场。"),
    ("ai_vs_ai", "1v1 AI 巅峰表演赛（AI 1P vs AI 2P）", "AI 自动同时接管 1P 与 2P 展开 60fps 实战内战，随时按 F11 可接管 1P 亲自上阵。"),
)


_MODEL_CACHE: dict[tuple[str, float], tuple[Any, str]] = {}


def load_ai_model(ckpt_path: Path) -> tuple[Any, str]:
    """Load Actor-only ONNX model (release) or PyTorch checkpoint (dev) onto CPU with 4 threads."""
    ensure_ai_backend()
    resolved = ckpt_path.resolve()
    if not resolved.exists():
        raise FileNotFoundError(f"找不到模型文件: {resolved}")
    key = (str(resolved), resolved.stat().st_mtime)
    if key in _MODEL_CACHE:
        return _MODEL_CACHE[key]

    if resolved.suffix.lower() == ".onnx":
        if OnnxFighterModel is None:
            core_dir = str(ROOT / "core")
            if core_dir not in sys.path:
                sys.path.insert(0, core_dir)
            from yyh_infer import OnnxFighterModel as _OnnxCls
            net = _OnnxCls(resolved)
        else:
            net = OnnxFighterModel(resolved)
        kind = net.kind
        _MODEL_CACHE[key] = (net, kind)
        return net, kind

    torch.set_num_threads(4)
    payload = torch.load(resolved, map_location="cpu", weights_only=False)
    fmt = payload.get("format", "")
    if fmt == "yyh-v5-crowd":
        net = StandaloneCrowdNetV5.load_checkpoint(payload, map_location="cpu")
        net.eval()
        kind = "v5-crowd"
    elif fmt == "yyh-v4-crowd":
        net = CrowdNetV4.load_checkpoint(payload, map_location="cpu")
        net.eval()
        kind = "v4-crowd"
    elif fmt == "yyh-v2-recurrent":
        net = FighterNetV2.load_checkpoint(payload, map_location="cpu")
        net.eval()
        kind = "v2-legacy" if net.legacy_v2_mask else "v3-duel"
    else:
        raise ValueError(f"不支持的模型格式 '{fmt}': {resolved.name}")

    _MODEL_CACHE[key] = (net, kind)
    return net, kind


def build_play_config(
    *,
    key_scheme: str = "wasd",
    custom_kb: dict[str, str] | None = None,
    custom_kb2: dict[str, str] | None = None,
    custom_pad: dict[str, list[str]] | None = None,
    zoom: int = 3,
    sound_on: bool = True,
    preserve_user_gamepad: bool = True,
) -> Path:
    """Create BizHawk 6-button config (emulator/yyh_play_config.ini) with custom keyboard & gamepad bindings."""
    base_src = PLAY_CONFIG if (preserve_user_gamepad and PLAY_CONFIG.exists()) else BASE_CONFIG
    cfg = json.loads(base_src.read_text(encoding="utf-8"))

    # 1. Force 6-button Genesis controller on BOTH Port 1 and Port 2
    gpgx_key = "BizHawk.Emulation.Cores.Consoles.Sega.gpgx.GPGX"
    ss = cfg.setdefault("CoreSyncSettings", {}).setdefault(gpgx_key, {})
    ss["UseSixButton"] = True
    ss["ControlTypeLeft"] = 1
    ss["ControlTypeRight"] = 1

    # 2. Crisp video scaling, strict 60fps clock throttle & Sega MD audio
    zoom_map = cfg.setdefault("TargetZoomFactors", {})
    zoom_map["GEN"] = int(max(1, min(5, zoom)))
    cfg["MainWindowMaximized"] = False
    cfg["ClockThrottle"] = True
    cfg["SpeedPercent"] = 100
    cfg["SoundEnabled"] = bool(sound_on)
    cfg["SoundEnabledNormal"] = bool(sound_on)
    cfg["SoundVolume"] = 100
    cfg["RunLuaDuringTurbo"] = True
    cfg["DisplayMessages"] = True
    cfg["DisplayFps"] = False
    cfg["DisplayFrameCounter"] = False
    cfg["DisplayInput"] = False
    if isinstance(cfg.get("Rewind"), dict):
        cfg["Rewind"]["Enabled"] = False

    # Keep Lua Console as a separate non-topmost window so our launcher can silently hide it
    cts = cfg.setdefault("CommonToolSettings", {})
    lc = cts.setdefault("BizHawk.Client.EmuHawk.LuaConsole", {})
    lc["FloatingWindow"] = True
    lc["TopMost"] = False

    # 3. Clear single-letter / gameplay-conflicting hotkeys so player bindings & F5/F9/F10/F11 never misfire
    hk = cfg.setdefault("HotkeyBindings", {})
    for conflict_name in (
        "Quick Save", "Quick Load", "Frame Advance", "Toggle read-only",
        "Seek To Green Arrow", "Set Marker", "Load State 5", "Load State 9",
        "Load State 10", "Load State 0", "Save State 0", "Analog Increment",
        "Analog Decrement", "Analog Maximum", "Analog Minimum", "RA Up",
        "RA Down", "RA Left", "RA Right", "RA Confirm", "RA Cancel",
        "RA Quit", "Open RA Overlay",
    ):
        if conflict_name in hk:
            hk[conflict_name] = ""

    # 4. Merge custom keyboard bindings with custom (or preserved/default) Xbox/DirectInput gamepad bindings
    trollers = cfg.setdefault("AllTrollers", {})
    gp = dict(trollers.get("GPGX Genesis Controller", {}))

    if key_scheme == "custom" and custom_kb:
        kb_map = {**KB_PRESET_WASD, **custom_kb}
    elif key_scheme == "arrows":
        kb_map = dict(KB_PRESET_ARROWS)
    else:
        kb_map = dict(KB_PRESET_WASD)

    p1_kb_used: set[str] = set()
    for short_key, biz_key, _label in KB_ACTIONS:
        kb_tok = kb_map.get(short_key, KB_PRESET_WASD[short_key]).strip()
        if kb_tok:
            p1_kb_used.add(kb_tok)
        if custom_pad and short_key in custom_pad and isinstance(custom_pad[short_key], list):
            pad_tokens = [t.strip() for t in custom_pad[short_key] if t and t.strip()]
        elif preserve_user_gamepad:
            existing_raw = gp.get(biz_key, "")
            existing_pads = [
                t.strip() for t in existing_raw.split(",")
                if t.strip() and _is_gamepad_or_mouse_token(t)
            ]
            pad_tokens = existing_pads if existing_pads else list(DEFAULT_PAD_TOKENS.get(biz_key, ()))
        else:
            pad_tokens = list(DEFAULT_PAD_TOKENS.get(biz_key, ()))
        tokens = ([kb_tok] if kb_tok else []) + pad_tokens
        gp[biz_key] = ", ".join(tokens)

    p1_kb_used_low: set[str] = {t.lower() for t in p1_kb_used}

    # Apply KB2 (or non-overlapping P2 defaults) + X2 gamepad bindings for all 12 actions
    kb2_map = {**KB2_PRESET_NUMPAD, **(custom_kb2 or {})}
    p2_pad_defaults: dict[str, tuple[str, ...]] = {
        "Up": ("X2 DpadUp", "X2 LStickUp", "J2 POV1U"),
        "Down": ("X2 DpadDown", "X2 LStickDown", "J2 POV1D"),
        "Left": ("X2 DpadLeft", "X2 LStickLeft", "J2 POV1L"),
        "Right": ("X2 DpadRight", "X2 LStickRight", "J2 POV1R"),
        "A": ("X2 X", "J2 B1"),
        "B": ("X2 A", "J2 B2"),
        "C": ("X2 Y", "J2 B4"),
        "X": ("X2 B", "J2 B3"),
        "Y": ("X2 LeftShoulder", "J2 B5"),
        "Z": ("X2 RightShoulder", "J2 B6"),
        "Start": ("X2 Start", "J2 B10"),
        "Mode": ("X2 Back", "J2 B9"),
    }
    p2_kb_used_low: set[str] = set()
    for short_key, _biz_p1, _label in KB_ACTIONS:
        biz_p2 = f"P2 {short_key}"
        kb2_tok = (kb2_map.get(short_key) or "").strip()
        toks: list[str] = []
        if kb2_tok and kb2_tok.lower() not in p1_kb_used_low:
            toks.append(kb2_tok)
            p2_kb_used_low.add(kb2_tok.lower())
        toks.extend(p2_pad_defaults.get(short_key, ()))
        gp[biz_p2] = ", ".join(toks)

    # Auto-clear any remaining BizHawk single-key hotkey that collides with P1 or P2 keyboard keys
    all_kb_used_low = p1_kb_used_low | p2_kb_used_low
    for hk_name, hk_val in list(hk.items()):
        if hk_val and hk_val.strip().lower() in all_kb_used_low:
            hk[hk_name] = ""

    trollers["GPGX Genesis Controller"] = gp
    PLAY_CONFIG.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return PLAY_CONFIG


def char_spec_to_rom_idx(spec: str | int | None) -> int:
    """Convert role_id ('14'..'34') to ROM builder index 1..11, or 0 for random."""
    if spec is None:
        return 0
    if isinstance(spec, int):
        return CHAR_TO_ROM_IDX.get(spec, 0)
    s = str(spec).strip().lower()
    if s in ("", "random", "manual"):
        return 0
    if s.isdigit():
        return CHAR_TO_ROM_IDX.get(int(s), 0)
    return 0


def stage_spec_to_rom_val(spec: str | int | None) -> int:
    """Convert stage choice ('0'..'14' even) to ROM 0xFFA061 value, or -1 for random."""
    if spec is None:
        return -1
    if isinstance(spec, int):
        return spec if spec in VALID_STAGE_IDS else -1
    s = str(spec).strip().lower()
    if s in ("", "random", "-1"):
        return -1
    if s.isdigit():
        v = int(s)
        return v if v in VALID_STAGE_IDS else -1
    return -1


def infer_ai_badge(ckpt_path: Path, mode: str) -> str:
    """Derive short crisp 3-4 char arcade HUD version tag (e.g. V3.0, V3.3, V6.4)."""
    name = ckpt_path.stem.lower()
    if "v30" in name:
        return "V3.0"
    if "v28" in name:
        return "V2.8"
    if "v27" in name:
        return "V2.7"
    if "v26" in name:
        return "V2.6"
    if "v25" in name:
        return "V2.5"
    if "v24" in name:
        return "V2.4"
    if "v23" in name:
        return "V2.3"
    if "v22" in name:
        return "V2.2"
    if "v21" in name:
        return "V2.1"
    if "v20" in name:
        return "V2.0"
    if "v64" in name:
        return "V6.4"
    if "v63" in name:
        return "V6.3"
    if "v62" in name:
        return "V6.2"
    if "v61" in name:
        return "V6.1"
    if "v60" in name or "v6_" in name:
        return "V6.0"
    if "v50" in name or "v5_" in name:
        return "V5.0"
    if "v44" in name:
        return "V3.1" if mode in ("1v1", "ai_vs_ai") else "V4.4"
    if "v43" in name:
        return "V3.1" if mode in ("1v1", "ai_vs_ai") else "V4.3"
    if "v42" in name:
        # V4.2 uses exact 0-forgetting frozen V3.1 in 1v1, and V4.2 CrowdNet in 1v3 / 2v2!
        return "V3.1" if mode in ("1v1", "ai_vs_ai") else "V4.2"
    if "v41" in name:
        return "V3.1" if mode in ("1v1", "ai_vs_ai") else "V4.1"
    if "v4_" in name or name.startswith("v4"):
        return "V3.1" if mode in ("1v1", "ai_vs_ai") else "V4.0"
    if "v33" in name:
        return "V3.3"
    if "v32" in name:
        return "V3.2"
    if "v31" in name:
        return "V3.1"
    if "v3_" in name or name.startswith("v3"):
        return "V3.0"
    if "v23" in name:
        return "V2.3"
    if "v22" in name:
        return "V2.2"
    if "v21" in name:
        return "V2.1"
    if "v2" in name:
        return "V2.0"
    return "AI"


def bootstrap_builder_savestates(
    rom_path: Path,
    rom_crc32: str,
    *,
    on_status: Callable[[dict[str, Any]], None] | None = None,
    lang: str = "zh",
) -> Path:
    """First-run automatic generation of the 3 post-Stage-Select builder savestates from the user's own ROM (~4s)."""
    crc_tag = (rom_crc32 or "default").upper()
    out_dir = LIVE_STATES_DIR / crc_tag
    out_dir.mkdir(parents=True, exist_ok=True)
    needed = ("build_2p.state", "build_4p_1h.state", "build_4p_2h.state")
    if all((out_dir / fn).exists() and (out_dir / fn).stat().st_size > 50_000 for fn in needed):
        return out_dir

    if not LUA_BOOTSTRAP_SCRIPT.exists():
        raise FileNotFoundError(tr(lang, "bs_err_missing", path=LUA_BOOTSTRAP_SCRIPT))

    if on_status is not None:
        try:
            on_status({"state": "loading", "text": tr(lang, "sess_bootstrap")})
        except Exception:
            pass
    _console(f"[Init] First run for ROM ({crc_tag}), auto-generating instant-entry cache (~4s)...")

    tmp_dir = Path(tempfile.gettempdir())
    ascii_rom = stage_ascii_rom(rom_path, crc_tag)
    ascii_bs = tmp_dir / "yyh_bootstrap_states.lua"
    shutil.copy2(LUA_BOOTSTRAP_SCRIPT, ascii_bs)

    tmp_2p = tmp_dir / f"yyh_bs_{crc_tag}_2p.state"
    tmp_4p_1h = tmp_dir / f"yyh_bs_{crc_tag}_4p_1h.state"
    tmp_4p_2h = tmp_dir / f"yyh_bs_{crc_tag}_4p_2h.state"
    status_out = tmp_dir / f"yyh_bs_{crc_tag}_status.txt"
    for f in (tmp_2p, tmp_4p_1h, tmp_4p_2h, status_out):
        f.unlink(missing_ok=True)

    cfg_lua = tmp_dir / "yyh_bootstrap_cfg.lua"
    cfg_lua.write_text(
        "return {\n"
        f'  out_2p = "{str(tmp_2p).replace(chr(92), "/")}",\n'
        f'  out_4p_1h = "{str(tmp_4p_1h).replace(chr(92), "/")}",\n'
        f'  out_4p_2h = "{str(tmp_4p_2h).replace(chr(92), "/")}",\n'
        f'  status_out = "{str(status_out).replace(chr(92), "/")}",\n'
        "}\n",
        encoding="utf-8",
    )

    cfg_ini = build_play_config(sound_on=False, preserve_user_gamepad=True)
    subprocess.run(
        [str(EMULATOR), f"--config={cfg_ini}", f"--lua={ascii_bs}", "--chromeless", str(ascii_rom)],
        cwd=str(ROOT),
        timeout=60,
    )
    st_txt = status_out.read_text(encoding="utf-8").strip() if status_out.exists() else "no status file"
    if not st_txt.startswith("OK:"):
        raise RuntimeError(tr(lang, "bs_err_failed", st=st_txt))

    for src, fn in ((tmp_2p, "build_2p.state"), (tmp_4p_1h, "build_4p_1h.state"), (tmp_4p_2h, "build_4p_2h.state")):
        shutil.copy2(src, out_dir / fn)
        src.unlink(missing_ok=True)
    status_out.unlink(missing_ok=True)
    _console(f"[Init] Instant-entry cache generated -> {out_dir}")
    return out_dir


def stage_builder_savestate(
    mode: str,
    *,
    rom_path: Path | None = None,
    rom_crc32: str = "",
    on_status: Callable[[dict[str, Any]], None] | None = None,
    lang: str = "zh",
) -> str:
    """Copy 6-button zero-click match-builder savestate to an ASCII temp path (auto-bootstrapping on first run)."""
    fname = {
        "1v1": "build_2p.state",
        "ai_vs_ai": "build_2p.state",
        "2v2": "build_4p_2h.state",
        "1v3": "build_4p_1h.state",
    }.get(mode, "build_2p.state")

    crc_tag = (rom_crc32 or "").upper()
    candidates = []
    if crc_tag:
        candidates.append(LIVE_STATES_DIR / crc_tag / fname)
    candidates.append(LIVE_STATES_DIR / fname)

    src = next((p for p in candidates if p.exists() and p.stat().st_size > 50_000), None)
    if src is None:
        if rom_path is None or not rom_path.exists():
            raise FileNotFoundError(f"Missing builder savestate and ROM: {fname}")
        gen_dir = bootstrap_builder_savestates(rom_path, crc_tag or "default", on_status=on_status, lang=lang)
        src = gen_dir / fname

    dst = Path(tempfile.gettempdir()) / f"yyh_live_{fname}"
    shutil.copy2(src, dst)
    return str(dst).replace("\\", "/")


def write_lua_cfg(
    *,
    mode: str,
    ai_p1: bool,
    ai_p2: bool,
    toggle_port: int,
    sound_on: bool,
    s0: int,
    s1: int,
    s2: int,
    s3: int,
    stage: int,
    seed: int,
    test_frames: int,
    hud_label: str,
    ai_badge: str = "AI",
    build_state: str = "",
    compat_manual: bool = False,
    debug_hitboxes: bool = False,
    record_replay: bool = False,
    replay_mode: bool = False,
    replay_file: str = "",
    replay_start_state: str = "",
    replay_verify_out: str = "",
    mod_patch: str = "",
    flexible_roster: bool = False,
    rec_ports: int = 2,
    rom_diff: int = 6,
    slot_brains: list[str] | None = None,
    slot_teams: list[int] | None = None,
    slot_ctrls: list[int] | None = None,
    ai_ports: list[bool] | None = None,
) -> Path:
    lines = [
        "return {",
        f'  mode = "{mode}",',
        f"  ai_p1 = {'true' if ai_p1 else 'false'},",
        f"  ai_p2 = {'true' if ai_p2 else 'false'},",
        f"  toggle_port = {int(toggle_port)},",
        f"  sound_on = {'true' if sound_on else 'false'},",
        f"  s0 = {int(s0)},",
        f"  s1 = {int(s1)},",
        f"  s2 = {int(s2)},",
        f"  s3 = {int(s3)},",
        f"  stage = {int(stage)},",
        f"  seed = {int(seed)},",
        f"  test_frames = {int(test_frames)},",
        f'  hud_label = "{hud_label}",',
        f'  ai_badge = "{ai_badge}",',
        f'  build_state = "{build_state}",',
        f"  compat_manual = {'true' if compat_manual else 'false'},",
        f"  debug_hitboxes = {'true' if debug_hitboxes else 'false'},",
        f"  record_replay = {'true' if record_replay else 'false'},",
        f"  replay_mode = {'true' if replay_mode else 'false'},",
        f'  replay_file = "{replay_file}",',
        f'  replay_start_state = "{replay_start_state}",',
        f'  replay_verify_out = "{replay_verify_out}",',
        f'  mod_patch = "{mod_patch}",',
        f"  flexible_roster = {'true' if flexible_roster else 'false'},",
        f"  rec_ports = {int(rec_ports)},",
        f"  rom_diff = {int(rom_diff)},",
    ]
    if slot_brains:
        lines.append("  slot_brains = { " + ", ".join(f'"{b}"' for b in slot_brains[:4]) + " },")
    if slot_teams:
        lines.append("  slot_teams = { " + ", ".join(str(int(x)) for x in slot_teams[:4]) + " },")
    if slot_ctrls:
        lines.append("  slot_ctrls = { " + ", ".join(str(int(x)) for x in slot_ctrls[:4]) + " },")
    if ai_ports:
        lines.append("  ai_ports = { " + ", ".join("true" if b else "false" for b in ai_ports[:4]) + " },")
    lines.append("}")
    text = "\n".join(lines) + "\n"
    # Write to pure ASCII temp path (100% immune to Windows Chinese-path dofile encoding issues!) + repo copy
    temp_cfg = Path(tempfile.gettempdir()) / "yyh_play_vs_ai_cfg.lua"
    temp_cfg.write_text(text, encoding="utf-8")
    LUA_CFG_PATH.write_text(text, encoding="utf-8")
    return temp_cfg


# ---- Local Bit-Exact Match Replay System (.yyhrep.gz) ---------------------
ROM_IDX_TO_CHAR_ID: dict[int, int] = {idx: cid for cid, idx in CHAR_TO_ROM_IDX.items()}
STAGE_ID_TO_NAME: dict[int, str] = {sid: name for sid, name in STAGE_INFO if sid >= 0}


def _rom_idx_cn_name(idx: int) -> str:
    cid = ROM_IDX_TO_CHAR_ID.get(int(idx))
    return CHAR_INFO[cid][0] if cid in CHAR_INFO else f"#{idx}"


def _rom_idx_en_name(idx: int) -> str:
    cid = ROM_IDX_TO_CHAR_ID.get(int(idx))
    return CHAR_INFO[cid][1] if cid in CHAR_INFO else f"#{idx}"


def _rom_idx_en_slug(idx: int) -> str:
    cid = ROM_IDX_TO_CHAR_ID.get(int(idx))
    return CHAR_INFO[cid][1].replace(" ", "") if cid in CHAR_INFO else f"c{idx}"


def _file_sha256_prefix(path: Path, n: int = 8) -> str:
    try:
        h = hashlib.sha256()
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()[:n].upper()
    except Exception:
        return ""


class MatchReplayRecorder:
    """Captures 60Hz frame-exact 2-port or 4-port pad inputs + 15Hz AI decision trace into .yyhrep.gz."""

    def __init__(
        self,
        *,
        preset_key: str,
        ai_badge: str,
        model_name: str,
        model_sha8: str,
        rom_crc32: str,
        rom_name: str,
        min_frames: int = 180,
    ) -> None:
        self.preset_key = preset_key
        self.ai_badge = ai_badge
        self.model_name = model_name
        self.model_sha8 = model_sha8
        self.rom_crc32 = rom_crc32
        self.rom_name = rom_name
        self.min_frames = max(1, int(min_frames))
        self.active = False
        self.anchor = "direct_build"
        self.start_state_b64 = ""
        self.mode = "1v1"
        self.slots: list[int] = [0, 0, 0, 0]
        self.teams: list[int] = [1, 0, 0, 4]
        self.stage: int = 0
        self.ai_p1_init = False
        self.ai_p2_init = False
        self.flexible_roster = False
        self.rec_ports = 2
        self.rom_diff = 6
        self.slot_brains: list[str] = ["none", "none", "none", "none"]
        self.slot_badges: list[str] = ["AI", "AI", "AI", "AI"]
        self.ai_ports: list[bool] = [False, False, False, False]
        self.char_mod: str = ""
        self.char_mods: list[dict[str, Any]] = []
        self.started_ts = ""
        self.frames = array("H")  # interleaved uint16 pad masks (rec_ports values per frame)
        self.decisions: list[list[Any]] = []
        self.last_fighters_raw: list[list[int]] = []

    def start_match(
        self,
        *,
        mode: str,
        slots: list[int],
        stage: int,
        ai_p1: bool,
        ai_p2: bool,
        teams: list[int] | None = None,
        anchor: str = "direct_build",
        start_state_b64: str = "",
        flexible_roster: bool = False,
        rec_ports: int = 0,
        rom_diff: int = 6,
        slot_brains: list[str] | None = None,
        slot_badges: list[str] | None = None,
        ai_ports: list[bool] | None = None,
        char_mod: str = "",
        char_mods: list[dict[str, Any]] | None = None,
    ) -> None:
        self.active = True
        self.anchor = str(anchor or "direct_build")
        self.start_state_b64 = str(start_state_b64 or "")
        self.mode = str(mode)
        self.flexible_roster = bool(flexible_roster)
        self.rec_ports = 4 if (int(rec_ports or 0) == 4 or self.flexible_roster) else 2
        self.rom_diff = int(rom_diff) if int(rom_diff) in (0, 2, 4, 6) else 6
        self.slots = [int(x) for x in (list(slots)[:4] + [0, 0, 0, 0])[:4]]
        if isinstance(teams, list) and len(teams) >= 2:
            self.teams = [int(x) for x in (list(teams)[:4] + [0, 0, 0, 0])[:4]]
        elif self.mode in ("1v1", "ai_vs_ai"):
            self.teams = [1, 0, 0, 4]
        elif self.mode in ("ffa", "4p"):
            self.teams = [1, 2, 3, 4]
        elif self.mode == "2v2":
            self.teams = [1, 1, 2, 2] if self.flexible_roster else [1, 2, 2, 1]
        else:
            self.teams = [1, 2, 2, 2]
        self.stage = int(stage)
        self.ai_p1_init = bool(ai_p1)
        self.ai_p2_init = bool(ai_p2)
        if isinstance(slot_brains, list) and len(slot_brains) >= 4:
            self.slot_brains = [str(x) for x in slot_brains[:4]]
        else:
            self.slot_brains = ["none", "none", "none", "none"]
        if isinstance(slot_badges, list) and len(slot_badges) >= 4:
            self.slot_badges = [str(x) for x in slot_badges[:4]]
        else:
            self.slot_badges = [self.ai_badge] * 4
        if isinstance(ai_ports, list) and len(ai_ports) >= 4:
            self.ai_ports = [bool(x) for x in ai_ports[:4]]
        else:
            self.ai_ports = [self.ai_p1_init, self.ai_p2_init, False, False]
        self.char_mod = str(char_mod or "").strip()
        self.char_mods = [dict(x) for x in (char_mods or []) if isinstance(x, dict)]
        self.started_ts = time.strftime("%Y-%m-%d %H:%M:%S")
        self.frames = array("H")
        self.decisions = []
        self.last_fighters_raw = []

    def append_frames(self, rec_list: list[int] | None) -> None:
        if not self.active or not rec_list:
            return
        stride = self.rec_ports
        n = (len(rec_list) // stride) * stride
        if n > 0:
            self.frames.extend(int(v) & 0xFFFF for v in rec_list[:n])

    def append_decision(
        self,
        fighters: list[tuple[Any, ...]],
        p1_act: int | None,
        p1_top3: list[list[Any]] | None,
        p2_act: int | None,
        p2_top3: list[list[Any]] | None,
    ) -> None:
        if not self.active:
            return
        frame_idx = len(self.frames) // self.rec_ports
        # Compact state snapshot per fighter: [slot, hp, sp, x, y, lane_neg, motion, pose, dizzy_timer]
        f_compact = [
            [int(f[0]), int(f[3]), int(f[4]), int(f[5]), int(f[6]), 1 if int(f[17]) < 0 else 0, int(f[11]), int(f[10]), int(f[22])]
            for f in fighters
        ]
        self.decisions.append([
            frame_idx,
            f_compact,
            p1_act,
            p1_top3 or [],
            p2_act,
            p2_top3 or [],
        ])

    def update_last_fighters(self, raw_fighters: list[list[int]] | None) -> None:
        if raw_fighters:
            self.last_fighters_raw = [[int(x) for x in row] for row in raw_fighters]

    def _infer_result(self, end_fighters: list[list[int]]) -> tuple[str, dict[str, int], list[list[int]]]:
        end_hps: dict[str, int] = {}
        digest: list[list[int]] = []
        team_alive: dict[int, bool] = {}
        p1_team = 1
        for row in end_fighters:
            # raw Lua fighter tuple: [slot, char_id, team, hp, sp, x, y, vx, vy, facing, pose, motion, ...]
            slot, _cid, team, hp, sp, x, y = int(row[0]), int(row[1]), int(row[2]), int(row[3]), int(row[4]), int(row[5]), int(row[6])
            mot = int(row[11]) if len(row) > 11 else 0
            if slot == 0 and team > 0:
                p1_team = team
            end_hps[str(slot)] = hp
            digest.append([slot, hp, sp, x, y, mot])
            if hp >= 0:
                team_alive[team] = True
            else:
                team_alive.setdefault(team, False)

        alive_teams = [t for t, ok in team_alive.items() if ok]
        if len(alive_teams) == 1:
            win_t = alive_teams[0]
            if self.mode in ("1v1", "ai_vs_ai"):
                res = "1P胜" if win_t == p1_team else "2P胜"
            elif self.mode in ("ffa", "4p", "3p") or len(team_alive) >= 3:
                win_slot = next((int(row[0]) for row in end_fighters if int(row[2]) == win_t and int(row[3]) >= 0), 0)
                res = f"{win_slot + 1}P胜"
            else:
                res = "我方胜" if win_t == p1_team else "敌方胜"
        elif len(alive_teams) == 0 and end_fighters:
            res = "平局"
        else:
            res = "未完"
        return res, end_hps, digest

    def finish_and_save(
        self,
        *,
        end_fighters: list[list[int]] | None = None,
        reason: str = "round_end",
        p1_style: str = "",
        p2_style: str = "",
    ) -> Path | None:
        if not self.active:
            return None
        self.active = False
        total_frames = len(self.frames) // self.rec_ports
        if total_frames < self.min_frames:
            return None

        ef = end_fighters if end_fighters else self.last_fighters_raw
        result_str, end_hps, digest = self._infer_result(ef)

        i0, i1, i2, i3 = self.slots
        matchup_cn = _format_matchup_from_slots(self.mode, self.slots, self.teams, _rom_idx_cn_name)
        if self.mode in ("1v1", "ai_vs_ai"):
            opp = i3 if i3 > 0 else next((x for x in (i1, i2) if x > 0), 0)
            slug = f"{_rom_idx_en_slug(i0)}_vs_{_rom_idx_en_slug(opp)}"
        elif self.mode == "2v2":
            ally = next((self.slots[k] for k in range(1, 4) if self.slots[k] > 0 and self.teams[k] == self.teams[0]), i3)
            slug = f"{_rom_idx_en_slug(i0)}_{_rom_idx_en_slug(ally)}_2v2"
        elif self.mode in ("1v3", "1v2", "3p", "4p", "ffa"):
            slug = f"{_rom_idx_en_slug(i0)}_{self.mode}"
        else:
            slug = f"{_rom_idx_en_slug(i0)}_match"

        # Guarantee little-endian bytes for cross-platform safety
        arr = array("H", self.frames)
        if sys.byteorder != "little":
            arr.byteswap()
        frames_b64 = base64.b64encode(arr.tobytes()).decode("ascii")

        payload: dict[str, Any] = {
            "format": "yyh-replay-v1",
            "anchor": self.anchor,
            "created_at": self.started_ts or time.strftime("%Y-%m-%d %H:%M:%S"),
            "mode": self.mode,
            "preset": self.preset_key,
            "ai_badge": self.ai_badge,
            "model_name": self.model_name,
            "model_sha8": self.model_sha8,
            "rom_crc32": self.rom_crc32,
            "rom_name": self.rom_name,
            "slots": self.slots,
            "teams": self.teams,
            "stage": self.stage,
            "stage_name": STAGE_ID_TO_NAME.get(self.stage, f"场地#{self.stage}"),
            "matchup_cn": matchup_cn,
            "ai_p1_init": self.ai_p1_init,
            "ai_p2_init": self.ai_p2_init,
            "flexible_roster": self.flexible_roster,
            "rec_ports": self.rec_ports,
            "rom_diff": self.rom_diff,
            "slot_brains": self.slot_brains,
            "slot_badges": self.slot_badges,
            "ai_ports": self.ai_ports,
            "p1_style": p1_style,
            "p2_style": p2_style,
            "total_frames": total_frames,
            "duration_s": round(total_frames / 60.0, 2),
            "reason": reason,
            "result": result_str,
            "end_hps": end_hps,
            "end_digest": digest,
            "frames_b64": frames_b64,
            "decisions": self.decisions,
        }
        if self.char_mod:
            payload["char_mod"] = self.char_mod
        if self.char_mods:
            payload["char_mods"] = self.char_mods
        if self.anchor in ("savestate", "gpgx_savestate") and self.start_state_b64:
            payload["start_state_b64"] = self.start_state_b64

        REPLAYS_DIR.mkdir(parents=True, exist_ok=True)
        ts_tag = time.strftime("%Y%m%d_%H%M%S")
        res_tag = {
            "1P胜": "P1WIN",
            "2P胜": "P2WIN",
            "3P胜": "P3WIN",
            "4P胜": "P4WIN",
            "我方胜": "WIN",
            "敌方胜": "LOSE",
            "平局": "DRAW",
        }.get(result_str, "PARTIAL")
        badge_clean = self.ai_badge.replace(".", "")
        fname = f"{ts_tag}_{self.mode}_{slug}_{badge_clean}_{res_tag}.yyhrep.gz"
        out_path = REPLAYS_DIR / fname
        # Avoid name collision within the same second
        suffix_i = 1
        while out_path.exists():
            out_path = REPLAYS_DIR / f"{ts_tag}_{suffix_i}_{self.mode}_{slug}_{badge_clean}_{res_tag}.yyhrep.gz"
            suffix_i += 1

        tmp_path = out_path.with_suffix(".tmp")
        with gzip.open(tmp_path, "wb", compresslevel=6) as gz:
            gz.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        tmp_path.replace(out_path)
        _prune_old_replays()
        _console(f"[回放] 已自动保存本地回放：{out_path.name}（{out_path.stat().st_size / 1024:.1f} KB，{total_frames / 60.0:.1f}s，{result_str}）")
        return out_path


def _prune_old_replays(max_keep: int = MAX_AUTO_REPLAYS) -> None:
    if not REPLAYS_DIR.exists():
        return
    files = sorted(
        (p for p in REPLAYS_DIR.glob("*.yyhrep.gz") if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for old in files[max_keep:]:
        try:
            old.unlink()
        except Exception:
            pass


def load_replay_data(path: Path) -> dict[str, Any]:
    with gzip.open(path, "rb") as gz:
        data = json.loads(gz.read().decode("utf-8"))
    if data.get("format") != "yyh-replay-v1":
        raise ValueError(f"不支持的回放格式：{data.get('format')}")
    return data


def list_replays() -> list[dict[str, Any]]:
    """Return all starred and recent local replays sorted newest-first (starred pinned on top)."""
    items: list[dict[str, Any]] = []
    for starred, folder in ((True, STARRED_REPLAYS_DIR), (False, REPLAYS_DIR)):
        if not folder.exists():
            continue
        for fp in folder.glob("*.yyhrep.gz"):
            if not fp.is_file():
                continue
            try:
                d = load_replay_data(fp)
                items.append({
                    "path": fp,
                    "starred": starred,
                    "mtime": fp.stat().st_mtime,
                    "size_kb": round(fp.stat().st_size / 1024.0, 1),
                    "created_at": d.get("created_at", ""),
                    "anchor": d.get("anchor", "direct_build"),
                    "mode": d.get("mode", "1v1"),
                    "slots": d.get("slots", [0, 0, 0, 0]),
                    "teams": d.get("teams"),
                    "stage": d.get("stage", 0),
                    "matchup_cn": d.get("matchup_cn", fp.stem),
                    "stage_name": d.get("stage_name", ""),
                    "ai_badge": d.get("ai_badge", "AI"),
                    "p1_style": d.get("p1_style", ""),
                    "p2_style": d.get("p2_style", ""),
                    "result": d.get("result", ""),
                    "duration_s": float(d.get("duration_s", 0.0)),
                    "total_frames": int(d.get("total_frames", 0)),
                    "decisions_count": len(d.get("decisions", ())),
                    "rom_crc32": d.get("rom_crc32", ""),
                    "rom_name": d.get("rom_name", ""),
                    "reason": d.get("reason", ""),
                    "flexible_roster": bool(d.get("flexible_roster", False)),
                    "rec_ports": int(d.get("rec_ports", 4 if d.get("flexible_roster") else 2)),
                    "slot_brains": d.get("slot_brains"),
                    "slot_badges": d.get("slot_badges"),
                    "char_mod": d.get("char_mod", ""),
                })
            except Exception:
                continue
    items.sort(key=lambda x: (0 if x["starred"] else 1, -x["mtime"]))
    return items


def toggle_star_replay(path: Path) -> Path:
    STARRED_REPLAYS_DIR.mkdir(parents=True, exist_ok=True)
    REPLAYS_DIR.mkdir(parents=True, exist_ok=True)
    is_starred = path.parent.resolve() == STARRED_REPLAYS_DIR.resolve()
    dst_dir = REPLAYS_DIR if is_starred else STARRED_REPLAYS_DIR
    dst = dst_dir / path.name
    shutil.move(str(path), str(dst))
    return dst


def launch_replay_viewer(
    replay_path: Path,
    *,
    rom_path: Path,
    rom_crc32: str,
    zoom: int = 3,
    sound_on: bool = True,
    hd_renderer: bool = False,
    hd_pack_dirs: list[Path] | None = None,
    debug_hitboxes: bool = False,
    verify_out: Path | None = None,
    chromeless: bool = False,
) -> subprocess.Popen[bytes]:
    """Launch HD-2D OpenGL 3.3 client (when hd_renderer=True) or BizHawk in 60fps bit-exact Replay Player mode."""
    data = load_replay_data(replay_path)
    mode = str(data.get("mode", "1v1"))
    slots = [int(x) for x in data.get("slots", [0, 0, 0, 0])]
    s0, s1, s2, s3 = (slots + [0, 0, 0, 0])[:4]
    stage = int(data.get("stage", 0))
    anchor = str(data.get("anchor", "direct_build"))
    raw_frames = base64.b64decode(data["frames_b64"])

    flexible_roster = bool(data.get("flexible_roster", False))
    rec_ports = int(data.get("rec_ports", 4 if flexible_roster else 2))
    if rec_ports not in (2, 4):
        rec_ports = 4 if flexible_roster else 2
    rom_diff = int(data.get("rom_diff", 6))
    if rom_diff not in (0, 2, 4, 6):
        rom_diff = 6

    saved_teams = data.get("teams")
    if isinstance(saved_teams, list) and len(saved_teams) >= 4:
        slot_teams = [int(x) for x in saved_teams[:4]]
    elif mode in ("1v1", "ai_vs_ai"):
        slot_teams = [1, 0, 0, 4]
    elif mode in ("ffa", "4p"):
        slot_teams = [1, 2, 3, 4]
    elif mode == "2v2":
        slot_teams = [1, 1, 2, 2] if flexible_roster else [1, 2, 2, 1]
    else:
        slot_teams = [1, 2, 2, 2]

    saved_brains = data.get("slot_brains")
    if isinstance(saved_brains, list) and len(saved_brains) >= 4:
        slot_brains = [str(x) for x in saved_brains[:4]]
    else:
        slot_brains = ["none", "none", "none", "none"]

    saved_badges = data.get("slot_badges")
    if isinstance(saved_badges, list) and len(saved_badges) >= 4:
        slot_badges = [str(x) for x in saved_badges[:4]]
    else:
        slot_badges = [str(data.get("ai_badge", "AI"))] * 4

    saved_ai_ports = data.get("ai_ports")
    if isinstance(saved_ai_ports, list) and len(saved_ai_ports) >= 4:
        ai_ports_r = [bool(x) for x in saved_ai_ports[:4]]
    else:
        ai_ports_r = [bool(data.get("ai_p1_init", False)), bool(data.get("ai_p2_init", True)), False, False]

    slot_ctrls = [0, 0, 0, 0]
    if flexible_roster:
        for s_idx in range(4):
            pp = seat_to_pad_port(mode, s_idx)
            if slot_brains[s_idx] in ("human", "ai") and 0 <= pp < 4:
                slot_ctrls[s_idx] = pp + 1

    runtime_mod_patch: Path | None = None
    mod_hud_names: dict[int, str] = {}
    mod_hud_ids: dict[int, str] = {}
    def _hud_label_for_mod(mp: Path) -> str:
        import zipfile as _zf
        try:
            with _zf.ZipFile(mp, "r") as zf:
                prof = json.loads(zf.read("character.json").decode("utf-8")).get("profile", {})
                lbl = str(prof.get("kanji") or "").strip()
                if not lbl:
                    raw_n = str(prof.get("name") or mp.stem).strip()
                    lbl = raw_n.split("(")[0].split("·")[0].strip()[:4]
                return lbl
        except Exception:
            return mp.stem[:4]

    char_mods_list = data.get("char_mods")
    if isinstance(char_mods_list, list) and char_mods_list:
        assignments: list[tuple[int, Path]] = []
        mod_slot_set: set[int] = set()
        for item in char_mods_list:
            if not isinstance(item, dict):
                continue
            sl = int(item.get("slot", -1))
            cm_path = resolve_char_mod_path(item.get("mod_id") or item.get("filename"))
            if 0 <= sl <= 10 and cm_path is not None and cm_path.exists() and sl not in mod_slot_set:
                assignments.append((sl, cm_path))
                mod_slot_set.add(sl)
                mod_hud_names[sl + 1] = _hud_label_for_mod(cm_path)
                mod_hud_ids[sl + 1] = str(item.get("mod_id") or cm_path.stem)
        if assignments:
            used_van = {(int(rid) - 1) for rid in (s0, s1, s2, s3) if 1 <= int(rid) <= 11 and (int(rid) - 1) not in mod_slot_set}
            runtime_mod_patch = prepare_runtime_multi_mod_patch(assignments, used_van, rom_path, rom_crc32 or "replay")
    else:
        char_mod_spec = str(data.get("char_mod") or "").strip()
        if char_mod_spec:
            cm_path = resolve_char_mod_path(char_mod_spec)
            if cm_path is not None and cm_path.exists():
                runtime_mod_patch = prepare_runtime_char_mod_patch(cm_path, rom_path, rom_crc32 or "replay")
                mod_hud_names[4] = _hud_label_for_mod(cm_path)
                mod_hud_ids[4] = cm_path.stem

    # Stage binary frames
    tmp_dir = Path(tempfile.gettempdir())
    bin_path = tmp_dir / "yyh_replay_inputs.bin"
    bin_path.write_bytes(raw_frames)

    # Full drop-in HD-2D replay playback for direct_build & native gpgx_savestate replays!
    # (Legacy BizHawk Waterbox 'savestate' anchors fall back seamlessly to BizHawk.)
    use_hd_replay = _has_hd_client() and (
        (hd_renderer and anchor != "savestate") or (anchor == "gpgx_savestate")
    )
    if use_hd_replay:
        replay_start_s = ""
        if anchor == "gpgx_savestate" and data.get("start_state_b64"):
            st_path = tmp_dir / "yyh_hd_replay_start.gpgxstate"
            st_path.write_bytes(base64.b64decode(data["start_state_b64"]))
            replay_start_s = str(st_path.resolve())
        crc_tag = (rom_crc32 or "default").upper()
        hd_state_dir = HD_STATES_DIR / crc_tag
        hd_state_dir.mkdir(parents=True, exist_ok=True)
        hd_cfg = tmp_dir / "yyh_hd_replay_cfg.txt"
        ai_badge = str(data.get("ai_badge", "AI"))
        cfg_lines = [
            "replay_mode=1",
            f"replay_file={bin_path.resolve()}",
            f"replay_start_state={replay_start_s}",
            f"replay_verify_out={str(verify_out.resolve()) if verify_out is not None else ''}",
            f"rom={rom_path.resolve()}",
            f"state_dir={hd_state_dir.resolve()}",
            f"mode={mode}",
            f"rec_ports={rec_ports}",
            f"ai_p1={1 if bool(data.get('ai_p1_init', False)) else 0}",
            f"ai_p2={1 if bool(data.get('ai_p2_init', True)) else 0}",
            f"sound_on={1 if (sound_on and verify_out is None) else 0}",
            f"debug_hitboxes={1 if debug_hitboxes else 0}",
            f"chromeless={1 if (chromeless or verify_out is not None) else 0}",
            f"zoom={int(zoom)}",
            f"s0={s0}",
            f"s1={s1}",
            f"s2={s2}",
            f"s3={s3}",
            f"stage={stage}",
            f"hud_label=REPLAY {ai_badge}",
            f"ai_badge={ai_badge}",
        ]
        if flexible_roster:
            cfg_lines.append("flexible_roster=1")
            cfg_lines.append(f"rom_diff={rom_diff}")
            for si in range(4):
                cfg_lines.append(f"slot_brain_{si}={slot_brains[si]}")
                cfg_lines.append(f"slot_team_{si}={slot_teams[si]}")
                cfg_lines.append(f"slot_badge_{si}={slot_badges[si]}")
        if runtime_mod_patch is not None:
            cfg_lines.append(f"mod_patch={runtime_mod_patch.resolve()}")
        for mslot1, mlabel in sorted(mod_hud_names.items()):
            if mlabel:
                cfg_lines.append(f"mod_name_{mslot1}={mlabel}")
        for mslot1, mid_val in sorted(mod_hud_ids.items()):
            if mid_val:
                cfg_lines.append(f"mod_id_{mslot1}={mid_val}")
        eff_packs = list(hd_pack_dirs) if hd_pack_dirs is not None else resolve_enabled_hd_pack_dirs()
        if eff_packs:
            cfg_lines.append("hd_packs=" + ";".join(str(Path(p).resolve()) for p in eff_packs))
        hd_cfg.write_text("\n".join(cfg_lines) + "\n", encoding="utf-8")
        _console(f"[Replay] Launching HD-2D OpenGL 3.3 replay viewer -> {replay_path.name} (flex={flexible_roster}, ports={rec_ports})")
        return _spawn_hd_client(hd_cfg)

    ascii_rom = stage_ascii_rom(rom_path, rom_crc32 or "replay")
    ascii_lua = stage_ascii_lua()

    replay_start_state_s = ""
    build_state_s = ""
    if anchor == "savestate" and data.get("start_state_b64"):
        st_path = tmp_dir / "yyh_replay_start.state"
        st_path.write_bytes(base64.b64decode(data["start_state_b64"]))
        replay_start_state_s = str(st_path).replace("\\", "/")
    else:
        st_mode_key = "2v2" if mode == "ffa" else mode
        build_state_s = stage_builder_savestate(st_mode_key, rom_path=rom_path, rom_crc32=rom_crc32 or "replay")

    cfg_path = build_play_config(zoom=zoom, sound_on=sound_on, preserve_user_gamepad=True)
    verify_str = str(verify_out).replace("\\", "/") if verify_out is not None else ""
    write_lua_cfg(
        mode=mode,
        ai_p1=bool(data.get("ai_p1_init", False)),
        ai_p2=bool(data.get("ai_p2_init", True)),
        toggle_port=1 if mode in ("1v3", "ai_vs_ai") else 2,
        sound_on=sound_on and (verify_out is None),
        s0=s0,
        s1=s1,
        s2=s2,
        s3=s3,
        stage=stage,
        seed=1,
        test_frames=0,
        hud_label=f"REPLAY {data.get('ai_badge', 'AI')}",
        ai_badge=str(data.get("ai_badge", "AI")),
        build_state=build_state_s,
        compat_manual=False,
        debug_hitboxes=bool(debug_hitboxes),
        record_replay=False,
        replay_mode=True,
        replay_file=str(bin_path).replace("\\", "/"),
        replay_start_state=replay_start_state_s,
        replay_verify_out=verify_str,
        mod_patch=(str(runtime_mod_patch.resolve()).replace("\\", "/") if runtime_mod_patch is not None else ""),
        flexible_roster=flexible_roster,
        rec_ports=rec_ports,
        rom_diff=rom_diff,
        slot_brains=slot_brains if flexible_roster else None,
        slot_teams=slot_teams if flexible_roster else None,
        slot_ctrls=slot_ctrls if flexible_roster else None,
        ai_ports=ai_ports_r if flexible_roster else None,
    )

    cmd = [
        str(EMULATOR),
        f"--config={cfg_path}",
        f"--lua={ascii_lua}",
    ]
    if chromeless or verify_out is not None:
        cmd.append("--chromeless")
    cmd.append(str(ascii_rom))

    proc = subprocess.Popen(cmd, cwd=str(ROOT))
    if not (chromeless or verify_out is not None):
        stop_evt = threading.Event()
        threading.Thread(
            target=_hide_bizhawk_lua_console,
            args=(proc.pid, stop_evt, 10.0),
            daemon=True,
        ).start()
    return proc


def decode_snapshot(msg: dict[str, Any]):
    """Convert Lua JSON snapshot into exact 24-tuple fighter & 6-tuple object structures."""
    fighters = []
    for raw in msg.get("fighters", ()):
        (
            slot, char_id, team, hp, spirit, x, y, vx, vy, facing,
            pose, motion, anim, anim_idx, anim_delay, anim_tick, flags,
            lane_off, stun_cur, stun_max, dizzy_timer, hiei_ptr,
        ) = raw
        lane_trans = (motion == 0x0F)
        airborne = bool(flags & 0x08) and (not lane_trans) and (motion != 0x13)
        buff_flags = 1 if (char_id == HIEI_ROLE_ID and hiei_ptr == HIEI_BUFF_PTR_VAL) else 0
        fighters.append((
            int(slot), int(char_id), int(team), int(hp), max(0, int(spirit)),
            int(x), int(y), int(vx), int(vy), int(facing),
            int(pose), int(motion), int(anim), int(anim_idx), int(anim_delay), int(anim_tick), int(flags),
            int(lane_off), lane_trans, airborne, int(stun_cur), max(1, int(stun_max)), int(dizzy_timer), buff_flags,
        ))
    objects = []
    for olist in msg.get("objects", ()):
        seat_objs = []
        for obj in olist:
            if obj is None:
                seat_objs.append(None)
            else:
                seat_objs.append(tuple(int(v) for v in obj))
        while len(seat_objs) < 3:
            seat_objs.append(None)
        objects.append(seat_objs[:3])
    return fighters, objects


class LiveAIAgent:
    """Streaming 4-frame neural fighter controller (supports zero-PyTorch ONNX Runtime and dev PyTorch models)."""

    def __init__(
        self,
        model: Any,
        target_slot: int,
        *,
        temperature: float = 0.25,
        human_pause: float = 0.0,
        style_id: int = -1,
        clean_rules: bool | None = None,
        single_lane: bool = False,
        decision_freq: int = 4,
        seed: int = 42,
    ) -> None:
        self.model = model
        self.is_onnx = hasattr(model, "step_duel") and hasattr(model, "step_v5_crowd")
        if self.is_onnx:
            self.is_v5_crowd = bool(model.is_v5_crowd)
            self.is_crowd = False
            self.num_styles = int(model.num_styles)
            self.v2_mode_dim = int(getattr(model, "v2_mode_dim", 0)) if not self.is_v5_crowd else 0
            self.adapt_dim = int(getattr(model, "adapt_dim", 0)) if not self.is_v5_crowd else 0
        else:
            self.is_v5_crowd = (StandaloneCrowdNetV5 is not None) and isinstance(model, StandaloneCrowdNetV5)
            self.is_crowd = (CrowdNetV4 is not None) and isinstance(model, CrowdNetV4)
            self.num_styles = int(getattr(model, "num_styles", 0)) if not (self.is_crowd or self.is_v5_crowd) else 0
            self.v2_mode_dim = int(getattr(model, "v2_mode_dim", 0)) if not (self.is_crowd or self.is_v5_crowd) else 0
            self.adapt_dim = int(getattr(model, "adapt_dim", 0)) if not (self.is_crowd or self.is_v5_crowd) else 0
        self.adapt_tracker = InRoundAdaptTracker() if (self.adapt_dim > 0 and InRoundAdaptTracker is not None) else None
        self.clean_rules = bool(clean_rules) if clean_rules is not None else (self.v2_mode_dim > 0)
        self.single_lane = bool(single_lane)
        self.decision_freq = max(4, int(decision_freq))
        self._mode_vec_np: Any = (
            np.array([encode_mode_vec(self.single_lane, self.decision_freq, self.clean_rules)], dtype=np.float32)
            if (self.v2_mode_dim > 0 and encode_mode_vec is not None)
            else None
        )
        self._mode_vec_tensor: Any = (
            torch.from_numpy(self._mode_vec_np)
            if (self._mode_vec_np is not None and not self.is_onnx)
            else None
        )
        # V3.0 Self-Healing Single-Lane fallback: if fighters ever end up on opposite lanes, engage Dual-Lane rejoin!
        self._mode_vec_dual_np: Any = (
            np.array([encode_mode_vec(False, self.decision_freq, self.clean_rules)], dtype=np.float32)
            if (self.single_lane and self.v2_mode_dim > 0 and encode_mode_vec is not None)
            else self._mode_vec_np
        )
        self._mode_vec_dual_tensor: Any = (
            torch.from_numpy(self._mode_vec_dual_np)
            if (self._mode_vec_dual_np is not None and not self.is_onnx)
            else self._mode_vec_tensor
        )
        self.requested_style = int(style_id)
        self.active_style = -1
        self._style_tensor: Any = None
        self.target_slot = int(target_slot)
        self.temperature = float(temperature)
        self.human_pause = float(human_pause)
        self.rng = np.random.default_rng(seed)

        self.stack = np.zeros((STACK_FRAMES, FRAME_SCALAR_DIM), dtype=np.float32)
        self._tmp_frame = np.zeros(FRAME_SCALAR_DIM, dtype=np.float32)
        self.cats = np.zeros(CAT_COUNT, dtype=np.int16)
        self.obj_cats = np.zeros(OBJ_CAT_COUNT, dtype=np.int16)

        self.crowd_global = np.zeros(CROWD_GLOBAL_DIM, dtype=np.float32)
        self.cg_stack = np.zeros((STACK_FRAMES, CROWD_GLOBAL_DIM), dtype=np.float32)
        self.own_status = np.zeros(OWN_STATUS_DIM, dtype=np.float32)
        self.foe_feats = np.zeros((MAX_FOES, FOE_FEAT_DIM), dtype=np.float32)
        self.foe_stack = np.zeros((MAX_FOES, STACK_FRAMES * FOE_FEAT_DIM), dtype=np.float32)
        self._slot_foe_hist: dict[int, np.ndarray] = {
            s: np.zeros((STACK_FRAMES, FOE_FEAT_DIM), dtype=np.float32) for s in range(4)
        }
        self.foe_cats = np.zeros((MAX_FOES, FOE_CAT_DIM), dtype=np.int16)
        self.hobj_feats = np.zeros((MAX_HOSTILE_OBJS, HOSTILE_OBJ_FEAT_DIM), dtype=np.float32)
        self.hobj_cats = np.zeros(MAX_HOSTILE_OBJS, dtype=np.int16)

        if self.is_onnx:
            self.onnx_hidden = np.zeros((1, V5_HIDDEN if self.is_v5_crowd else ACTOR_HIDDEN), dtype=np.float32)
            self.base_hidden = None
            self.crowd_hidden = None
            self.v5_hidden = None
        else:
            self.onnx_hidden = None
            self.base_hidden = torch.zeros(1, TOTAL_HIDDEN, dtype=torch.float32)
            self.crowd_hidden = torch.zeros(1, CROWD_HIDDEN, dtype=torch.float32)
            self.v5_hidden = torch.zeros(1, V5_HIDDEN, dtype=torch.float32)
        self.pad_queue: deque[int] = deque()

        self.initialized = False
        self.round_frame = 0
        self.last_offense_frame = 0
        self.empty_bounces = 0
        self.last_lane_switch = -9999
        self.throws_used = 0
        self.last_throw_frame = -9999
        self.last_dash_fwd_frame = -9999
        self.last_fwd_edge_frame = -9999
        self.prev_fwd_held = False
        self.last_move_or_db_frame = -9999
        self.last_foe_lane_trans_frame = -9999
        self.prev_foe_lane: bool | None = None
        self.hold_ticks_left = 0
        self.hold_sustain_act = 0
        self.prev_own_lane: bool | None = None
        self.prev_action = 0
        self.prev_primary_slot = -1
        self.prev_foe_hps: dict[int, int] = {}
        self.prev_all_hp_sum: int | None = None
        self.mutual_nodmg_frames = 0
        self.far_idle_frames = 0
        self.recent_actions: deque[int] = deque(maxlen=16)
        self.last_char_id = -1
        self.last_action_text = ""
        self.last_top3: list[list[Any]] = []
        self.decisions = 0
        self.skills_cast = 0
        self.supers_cast = 0
        self.dash_b_events = 0
        self.rom_dash_b_events = 0
        self.prev_own_mot = 0
        self.post_move_22_events = 0
        self.lane_trap_throws = 0
        self.lane_switches = 0

    def pick_style(self, avoid: int | None = None) -> int:
        if self.num_styles <= 0:
            self.active_style = -1
            self._style_tensor = None
            return -1
        if 0 <= self.requested_style < self.num_styles:
            z = self.requested_style
        else:
            choices = [k for k in range(self.num_styles) if k != avoid] or list(range(self.num_styles))
            z = int(self.rng.choice(choices))
        self.active_style = z
        self._style_tensor = None if self.is_onnx else torch.tensor([z], dtype=torch.long)
        return z

    @property
    def active_style_tag(self) -> str:
        return STYLE_SHORT.get(self.active_style, "")

    def reset(self, *, avoid_style: int | None = None) -> None:
        self.stack.fill(0.0)
        self.cg_stack.fill(0.0)
        self.foe_stack.fill(0.0)
        for arr in self._slot_foe_hist.values():
            arr.fill(0.0)
        if self.is_onnx:
            self.onnx_hidden.fill(0.0)
        else:
            self.base_hidden.zero_()
            self.crowd_hidden.zero_()
            self.v5_hidden.zero_()
        self.pad_queue.clear()
        if self.adapt_tracker is not None:
            self.adapt_tracker.reset()
        self.initialized = False
        self.round_frame = 0
        self.last_offense_frame = 0
        self.empty_bounces = 0
        self.last_lane_switch = -9999
        self.throws_used = 0
        self.last_throw_frame = -9999
        self.last_dash_fwd_frame = -9999
        self.last_fwd_edge_frame = -9999
        self.prev_fwd_held = False
        self.last_move_or_db_frame = -9999
        self.last_foe_lane_trans_frame = -9999
        self.prev_foe_lane = None
        self.hold_ticks_left = 0
        self.hold_sustain_act = 0
        self.prev_own_mot = 0
        self.prev_own_lane = None
        self.prev_action = 0
        self.prev_primary_slot = -1
        self.prev_foe_hps.clear()
        self.prev_all_hp_sum = None
        self.mutual_nodmg_frames = 0
        self.far_idle_frames = 0
        self.recent_actions.clear()
        self.last_char_id = -1
        self.last_action_text = ""
        self.last_top3 = []
        eff_avoid = self.active_style if (avoid_style is None and self.requested_style < 0 and self.active_style >= 0) else avoid_style
        self.pick_style(avoid=eff_avoid)

    def decide(self, fighters, objects) -> tuple[list[int], str]:
        if self.is_onnx:
            return self._decide_nograd(fighters, objects)
        with torch.no_grad():
            return self._decide_nograd(fighters, objects)

    def _decide_nograd(self, fighters, objects) -> tuple[list[int], str]:
        own_idx = -1
        for i, f in enumerate(fighters):
            if f[0] == self.target_slot:
                own_idx = i
                break
        if own_idx < 0:
            return [0, 0, 0, 0], ""

        own = fighters[own_idx]
        if own[3] < 0:
            self.pad_queue.clear()
            return [0, 0, 0, 0], "KO"

        # Detect fresh round / character change automatically
        all_full = all(f[3] == MAX_HP for f in fighters)
        had_damage = any(hp < MAX_HP for hp in self.prev_foe_hps.values())
        if (not self.initialized) or (own[1] != self.last_char_id) or (all_full and had_damage):
            self.reset()

        ordered = select_ordered_foes(fighters, own_idx, self.prev_primary_slot)
        if not ordered:
            return [0, 0, 0, 0], "WIN"

        primary_idx = ordered[0]
        new_primary_slot = fighters[primary_idx][0]
        primary_switched = self.initialized and (self.prev_primary_slot >= 0) and (new_primary_slot != self.prev_primary_slot)
        self.prev_primary_slot = new_primary_slot

        # Track offense, real-hit mutual deadlock timer (ignores 1-HP chip-on-block loops!), & lane bounces
        for fi in ordered:
            f = fighters[fi]
            prev_hp = self.prev_foe_hps.get(f[0], f[3])
            if f[3] < prev_hp:
                self.last_offense_frame = self.round_frame
                self.empty_bounces = 0
            self.prev_foe_hps[f[0]] = f[3]

        cur_hp_sum = sum(max(0, f[3]) for f in fighters)
        any_hitstun_or_dizzy = any((f[11] in HITSTUN_MOTIONS) or (f[11] == DIZZY_MOTION) for f in fighters)
        if self.prev_all_hp_sum is None:
            self.prev_all_hp_sum = cur_hp_sum
            self.mutual_nodmg_frames = 0
        elif any_hitstun_or_dizzy or (self.prev_all_hp_sum - cur_hp_sum >= 4):
            self.prev_all_hp_sum = cur_hp_sum
            self.mutual_nodmg_frames = 0
            self.recent_actions.clear()
        else:
            self.mutual_nodmg_frames += STEP_FRAMES

        own_lane = own[17] < 0
        if self.prev_own_lane is not None and own_lane != self.prev_own_lane:
            self.lane_switches += 1
            if (self.round_frame - self.last_lane_switch) <= 180 and (self.round_frame - self.last_offense_frame) > 60:
                self.empty_bounces = min(5, self.empty_bounces + 1)
            self.last_lane_switch = self.round_frame
        self.prev_own_lane = own_lane

        foe = fighters[primary_idx]
        own_mot = own[11]
        if self.prev_own_mot == DASH_FWD_MOTION and own_mot in (0x80, 0x81, 0x84):
            self.rom_dash_b_events += 1
        self.prev_own_mot = own_mot
        own_air = bool(own[19])
        foe_mot = foe[11]
        dx_primary = abs(int(foe[5]) - int(own[5]))
        any_live_proj = any(
            (o is not None and o[0] != 0)
            for grp in (objects or ())
            for o in (grp or ())
        )
        foe_far_threat = (foe_mot == DASH_FWD_MOTION) or (foe_mot >= 0x80) or any_live_proj
        if len(ordered) == 1 and dx_primary >= 115 and (not foe_far_threat) and own_mot in (0x00, 0x01, 0x09, 0x0A):
            self.far_idle_frames += STEP_FRAMES
        else:
            self.far_idle_frames = 0
        foe_lane = foe[17] < 0
        if bool(foe[18]) or (self.prev_foe_lane is not None and foe_lane != self.prev_foe_lane):
            self.last_foe_lane_trans_frame = self.round_frame
        self.prev_foe_lane = foe_lane

        if own_mot == 0x84 and not own_air:
            self.last_move_or_db_frame = self.round_frame
        if own_mot == DASH_FWD_MOTION:
            self.last_dash_fwd_frame = self.round_frame
            if not own_air:
                self.last_move_or_db_frame = self.round_frame
        elif (own_mot == DASH_BACK_MOTION or own_mot in WALK_MOTIONS) and not own_air:
            self.last_move_or_db_frame = self.round_frame

        if (own[11], own[10]) == THROW_SIGNATURE and (self.round_frame - self.last_throw_frame) > 45:
            self.throws_used += 1
            self.last_throw_frame = self.round_frame

        n_total_enemies = len(ordered)
        use_crowd = self.is_crowd and (n_total_enemies >= 2)
        idle_now = self.round_frame - self.last_offense_frame

        if n_total_enemies == 1:
            # Bit-exact 1v1 observation layout (respects seat=0 for P1, seat=1 for P2!)
            if self.target_slot == 0:
                pair_f = [fighters[own_idx], fighters[primary_idx]]
                pair_o = [objects[own_idx], objects[primary_idx]]
                seat = 0
            else:
                pair_f = [fighters[primary_idx], fighters[own_idx]]
                pair_o = [objects[primary_idx], objects[own_idx]]
                seat = 1
            round_limit = 3600
        else:
            # Multi-opponent 1v2 / 1v3 / 2v2 layout (exact CrowdArenaEnv parity!)
            pair_f = [fighters[own_idx], fighters[primary_idx]]
            pair_o = [objects[own_idx], objects[primary_idx]]
            seat = 0
            round_limit = 5400

        mask_np = encode_frame(
            pair_f,
            pair_o,
            seat,
            frame=self.round_frame,
            round_limit=round_limit,
            idle_frames=idle_now,
            empty_bounces=self.empty_bounces,
            throws_used=(self.throws_used if (self.is_v5_crowd or self.v2_mode_dim > 0) else 0),
            prev_action=self.prev_action,
            out_scalars=self._tmp_frame,
            out_cats=self.cats,
            out_obj_cats=self.obj_cats,
        )
        same_lane_now = (own[17] < 0) == (foe[17] < 0)
        if n_total_enemies == 1 and (self.clean_rules or self.single_lane) and apply_human_rules_mask is not None:
            apply_human_rules_mask(
                mask_np,
                own[1],
                airborne=own_air,
                single_lane=self.single_lane,
                same_lane=same_lane_now,
                ban_dash_b=self.clean_rules,
                post_dash_frames=self.round_frame - self.last_dash_fwd_frame,
                ban_post_move_22=self.clean_rules,
                post_move_or_db_frames=self.round_frame - self.last_move_or_db_frame,
                foe_dizzy=(foe_mot == DIZZY_MOTION),
                ban_lane_trap_throw=self.clean_rules,
                foe_post_lane_frames=self.round_frame - self.last_foe_lane_trans_frame,
            )

        first_step = not self.initialized
        if first_step:
            self.stack[:, :] = self._tmp_frame[None, :]
            self.initialized = True
            self.last_char_id = own[1]
        else:
            self.stack[:-1, :] = self.stack[1:, :]
            self.stack[-1, :] = self._tmp_frame

        own_tf = any((o is not None and o[0] == TIME_FREEZE_ROUTINE) for o in (objects[own_idx] or ()))
        in_exec = (
            (own_mot == GUARDSTUN_MOTION)
            or (foe_mot in HITSTUN_MOTIONS)
            or (foe_mot in THROW_TUMBLE_MOTIONS)
            or (foe_mot == DIZZY_MOTION)
            or ((self.round_frame - self.last_throw_frame) <= 95)
            or own_tf
        )

        # Layer-1 pure-mechanics queue cleanliness:
        # 1. If in 0x2B dizzy, clear any stale pre-dizzy queue/hold so wakeup starts fresh.
        # 2. If a 28f B_charge startup macro was interrupted by hitstun or spirit already reached MAX_HP (223), abort stale holds.
        if own_mot == DIZZY_MOTION:
            self.pad_queue.clear()
            self.hold_ticks_left = 0
        elif self.prev_action == CHARGE_ACTION_ID and self.pad_queue and (own_mot in HITSTUN_MOTIONS or own[4] >= MAX_HP):
            self.pad_queue.clear()

        # Native V2.x Dual-Rate Neutral Cadence Hold: exact ArenaEnv parity (4f in combos/guardstun, freq-scaled in neutral!)
        if (
            (n_total_enemies == 1 or not self.is_v5_crowd)
            and self.decision_freq > STEP_FRAMES
            and len(self.pad_queue) < STEP_FRAMES
            and self.hold_ticks_left > 0
            and (not in_exec)
        ):
            self.hold_ticks_left -= 1
            s_act = self.hold_sustain_act
            s_pads, _, _ = action_pads(own[1], own[9], s_act, motion=own[11])
            self.pad_queue.extend(s_pads)
            if (not own_air) and (s_act in HORIZ_MOVE_ACTIONS):
                self.last_move_or_db_frame = self.round_frame
            self.round_frame += STEP_FRAMES
            out_pads = [self.pad_queue.popleft() if self.pad_queue else 0 for _ in range(STEP_FRAMES)]
            return out_pads, self.last_action_text

        sc_np = self.stack.reshape(1, OBS_SCALAR_DIM)
        ca_np = self.cats[None, :].astype(np.int64)
        oc_np = self.obj_cats[None, :].astype(np.int64)
        mk_np = mask_np[None, :]

        if self.is_v5_crowd:
            encode_crowd_features(
                fighters, objects, own_idx, ordered,
                out_global=self.crowd_global, out_foe_feats=self.foe_feats,
                out_foe_cats=self.foe_cats, out_hobj_feats=self.hobj_feats, out_hobj_cats=self.hobj_cats,
            )
            encode_own_status(own, primary_switched=primary_switched, out=self.own_status)
            if first_step:
                self.cg_stack[:, :] = self.crowd_global[None, :]
                for arr in self._slot_foe_hist.values():
                    arr.fill(0.0)
                for k, fi in enumerate(ordered[:MAX_FOES]):
                    self._slot_foe_hist[fighters[fi][0]][:, :] = self.foe_feats[k][None, :]
            else:
                self.cg_stack[:-1, :] = self.cg_stack[1:, :]
                self.cg_stack[-1, :] = self.crowd_global
                for k, fi in enumerate(ordered[:MAX_FOES]):
                    hist = self._slot_foe_hist[fighters[fi][0]]
                    hist[:-1, :] = hist[1:, :]
                    hist[-1, :] = self.foe_feats[k]
            self.foe_stack.fill(0.0)
            for k, fi in enumerate(ordered[:MAX_FOES]):
                self.foe_stack[k, :] = self._slot_foe_hist[fighters[fi][0]].reshape(-1)
            if self.is_onnx:
                logits_np, self.onnx_hidden = self.model.step_v5_crowd(
                    sc_np, ca_np, oc_np, mk_np,
                    self.cg_stack.reshape(1, -1),
                    self.own_status[None, :],
                    self.foe_stack[None, :, :],
                    self.foe_cats[None, :, :].astype(np.int64),
                    self.hobj_feats[None, :, :],
                    self.hobj_cats[None, :].astype(np.int64),
                    self.onnx_hidden,
                )
            else:
                logits_t, _, self.v5_hidden = self.model.step(
                    torch.from_numpy(sc_np), torch.from_numpy(ca_np), torch.from_numpy(oc_np), torch.from_numpy(mk_np),
                    torch.from_numpy(self.cg_stack.reshape(1, -1)),
                    torch.from_numpy(self.own_status[None, :]),
                    torch.from_numpy(self.foe_stack[None, :, :]),
                    torch.from_numpy(self.foe_cats[None, :, :].astype(np.int64)),
                    torch.from_numpy(self.hobj_feats[None, :, :]),
                    torch.from_numpy(self.hobj_cats[None, :].astype(np.int64)),
                    self.v5_hidden,
                    act_only=True,
                )
                logits_np = logits_t.numpy()
        elif self.is_crowd:
            if use_crowd:
                encode_crowd_features(
                    fighters,
                    objects,
                    own_idx,
                    ordered,
                    out_global=self.crowd_global,
                    out_foe_feats=self.foe_feats,
                    out_foe_cats=self.foe_cats,
                    out_hobj_feats=self.hobj_feats,
                    out_hobj_cats=self.hobj_cats,
                )
                encode_own_status(own, primary_switched=primary_switched, out=self.own_status)
                g_t = torch.tensor([True], dtype=torch.bool)
            else:
                g_t = torch.tensor([False], dtype=torch.bool)

            logits_t, _, self.base_hidden, self.crowd_hidden, _, _ = self.model.step(
                torch.from_numpy(sc_np),
                torch.from_numpy(ca_np),
                torch.from_numpy(oc_np),
                torch.from_numpy(mk_np),
                self.base_hidden,
                self.crowd_hidden,
                torch.from_numpy(self.crowd_global[None, :]),
                torch.from_numpy(self.foe_feats[None, :, :]),
                torch.from_numpy(self.foe_cats[None, :, :].astype(np.int64)),
                torch.from_numpy(self.hobj_feats[None, :, :]),
                torch.from_numpy(self.hobj_cats[None, :].astype(np.int64)),
                g_t,
                own_status=torch.from_numpy(self.own_status[None, :]),
                act_only=True,
            )
            logits_np = logits_t.numpy()
        else:
            av_np = None
            av_t = None
            if self.adapt_tracker is not None:
                av_vec = self.adapt_tracker.update(
                    own, foe, objects[primary_idx],
                    frame=self.round_frame,
                    own_action=self.prev_action,
                    step_frames=0 if (not self.initialized) else STEP_FRAMES,
                )
                av_np = av_vec[None, :]
                if not self.is_onnx:
                    av_t = torch.from_numpy(av_np)
            if self.num_styles > 0 and self.active_style < 0:
                self.pick_style()
            eff_mv_np = self._mode_vec_dual_np if (self.single_lane and not same_lane_now) else self._mode_vec_np
            eff_mv_t = self._mode_vec_dual_tensor if (self.single_lane and not same_lane_now) else self._mode_vec_tensor
            if self.is_onnx:
                logits_np, self.onnx_hidden = self.model.step_duel(
                    sc_np, ca_np, oc_np, mk_np, self.onnx_hidden,
                    style_id=self.active_style,
                    mode_vec=eff_mv_np,
                    adapt_vec=av_np,
                )
            else:
                if self.num_styles > 0 and self._style_tensor is None:
                    self.pick_style()
                logits_t, _, self.base_hidden = self.model.step(
                    torch.from_numpy(sc_np), torch.from_numpy(ca_np), torch.from_numpy(oc_np), torch.from_numpy(mk_np),
                    self.base_hidden, act_only=True, style_id=self._style_tensor, mode_vec=eff_mv_t, adapt_vec=av_t,
                )
                logits_np = logits_t.numpy()

        self.round_frame += STEP_FRAMES
        self.decisions += 1

        if len(self.pad_queue) < STEP_FRAMES:
            # Optional humanized pacing for non-grandmaster difficulty presets
            own_mot = own[11]
            foe_mot = fighters[primary_idx][11]
            in_danger = (own_mot in HITSTUN_MOTIONS) or (own_mot == DIZZY_MOTION)
            in_sharp_combat = in_danger or (foe_mot in HITSTUN_MOTIONS) or (foe_mot == DIZZY_MOTION)
            if self.human_pause > 0.0 and (not in_danger) and (float(self.rng.random()) < self.human_pause):
                act = 0  # Neutral 4f breather
                self.last_top3 = [[0, 1.0]]
            else:
                lv = logits_np[0].astype(np.float64)
                # Context-Adaptive Nucleus Nash Decoding:
                # - Sharp base_T (0.25) during combos, hitstun, dizzy punishes & fast neutral (<1.2s) -> 0 combo drops!
                # - During >=1.2s zero-real-hit standoffs / blocked loops, smoothly unlock the model's OWN trained
                #   mixed strategy strictly inside top_p=0.90 (T=1.0 nucleus) so ZERO blunders are sampled, plus mild
                #   non-guard repeat softening after 2.0s to break deterministic "poke-block-poke-block" cycles!
                eff_t = self.temperature
                if self.v2_mode_dim > 0 and in_exec and eff_t > 0.22:
                    # Crisp combo/guardstun execution while keeping rich neutral variety!
                    eff_t = 0.22
                work_lv = lv
                if (not in_sharp_combat) and self.temperature > 0.05 and self.mutual_nodmg_frames >= 72:
                    frac = min(1.0, (self.mutual_nodmg_frames - 72) / 168.0)
                    max_standoff_t = 0.65 if self.num_styles > 0 else 0.95
                    eff_t = max(self.temperature, self.temperature + (max_standoff_t - self.temperature) * frac)
                    p1 = np.exp(np.clip(lv - np.max(lv), -60.0, 0.0))
                    p1_sum = p1.sum()
                    if p1_sum > 0.0 and np.isfinite(p1_sum):
                        p1 /= p1_sum
                        order = np.argsort(-p1)
                        csum = np.cumsum(p1[order])
                        cutoff = int(np.searchsorted(csum, 0.90)) + 1
                        keep = np.zeros(ACTION_COUNT, dtype=bool)
                        keep[order[: max(2, min(ACTION_COUNT, cutoff))]] = True
                        work_lv = np.where(keep, lv, -1e9)
                        if self.mutual_nodmg_frames >= 120 and self.recent_actions:
                            counts = Counter(self.recent_actions)
                            pen = 0.35 * min(1.0, (self.mutual_nodmg_frames - 120) / 180.0)
                            for a_id, cnt in counts.items():
                                if cnt >= 3 and a_id not in GUARD_ACTION_IDS:
                                    work_lv[a_id] -= pen * (cnt - 2)
                if self.far_idle_frames >= 36 and PASSIVE_FAR_ACTION_IDS:
                    # V2.4 Safe Far-Range Anti-Statue Safeguard: when safe at full screen (dx>=115, zero projectiles,
                    # opponent passive) and standing/guarding >=0.6s, suppress empty passive/guard actions so the
                    # neural network's own trained proactive choice (charge / projectile / dash / approach) takes over!
                    far_lv = lv.copy() if self.far_idle_frames >= 60 else work_lv.copy()
                    far_ramp = min(1.0, (self.far_idle_frames - 32) / 36.0)
                    far_pen = 1e6 if self.far_idle_frames >= 60 else 6.0 * far_ramp
                    for pid in PASSIVE_FAR_ACTION_IDS:
                        if pid < ACTION_COUNT:
                            far_lv[pid] -= far_pen
                    if np.any(far_lv > -1e5):
                        work_lv = far_lv

                if eff_t <= 0.05:
                    act = int(np.argmax(work_lv))
                    p_raw = np.exp(np.clip(lv - np.max(lv), -60.0, 0.0))
                    p_raw /= max(1e-12, float(p_raw.sum()))
                    top_idx = np.argsort(-p_raw)[:3]
                    self.last_top3 = [[int(i), round(float(p_raw[i]), 3)] for i in top_idx]
                else:
                    scaled = (work_lv - np.max(work_lv)) / eff_t
                    probs = np.exp(np.clip(scaled, -60.0, 0.0))
                    psum = probs.sum()
                    if psum <= 0.0 or not np.isfinite(psum):
                        act = int(np.argmax(work_lv))
                        self.last_top3 = [[act, 1.0]]
                    else:
                        probs /= psum
                        act = int(self.rng.choice(ACTION_COUNT, p=probs))
                        top_idx = np.argsort(-probs)[:3]
                        self.last_top3 = [[int(i), round(float(probs[i]), 3)] for i in top_idx]

            if n_total_enemies == 1 and (not own_air):
                if act in DASH_B_BLOCKED_SET and (self.round_frame - STEP_FRAMES - self.last_dash_fwd_frame) <= DASH_B_LOCKOUT_FRAMES:
                    self.dash_b_events += 1
                if (act in LANE_TRAP_THROW_BLOCKED_SET or act == FA_THROW_ACTION) and (self.round_frame - STEP_FRAMES - self.last_foe_lane_trans_frame) <= LANE_TRAP_THROW_LOCKOUT_FRAMES:
                    self.lane_trap_throws += 1
                if act >= BASE_ACTIONS and SKILL_IS_22_GROUND is not None:
                    ridx_s = ROLE_TO_IDX.get(own[1], -1)
                    slot_s = act - BASE_ACTIONS
                    if (
                        ridx_s >= 0
                        and SKILL_IS_22_GROUND[ridx_s, slot_s]
                        and (foe_mot != DIZZY_MOTION)
                        and (self.round_frame - STEP_FRAMES - self.last_move_or_db_frame) <= HUMAN_22_SETTLE_FRAMES
                    ):
                        self.post_move_22_events += 1

            pads, skill_name, is_super = action_pads(own[1], own[9], act, motion=own[11])
            self.pad_queue.extend(pads)
            self.prev_action = act
            if act == Z_DASH_FWD_ACTION:
                self.last_dash_fwd_frame = self.round_frame - STEP_FRAMES
            fwd_now = (act in FWD_DIR_ACTIONS)
            if fwd_now and (not self.prev_fwd_held):
                f_act = self.round_frame - STEP_FRAMES
                if (f_act - self.last_fwd_edge_frame) <= DOUBLE_TAP_DASH_WINDOW_FRAMES:
                    self.last_dash_fwd_frame = f_act
                self.last_fwd_edge_frame = f_act
            self.prev_fwd_held = fwd_now
            if (not own_air) and ((act in HORIZ_MOVE_ACTIONS) or (act in CROUCH_B_ACTIONS)):
                self.last_move_or_db_frame = self.round_frame - STEP_FRAMES
            ticks_per_dec = max(1, self.decision_freq // STEP_FRAMES)
            if (
                n_total_enemies == 1
                and ticks_per_dec > 1
                and (not in_exec)
                and len(pads) <= STEP_FRAMES
                and sustain_action_for_hold is not None
            ):
                self.hold_ticks_left = ticks_per_dec - 1
                self.hold_sustain_act = sustain_action_for_hold(act)
            else:
                self.hold_ticks_left = 0
            self.recent_actions.append(act)
            if skill_name is not None:
                self.skills_cast += 1
                if is_super:
                    self.supers_cast += 1
                    self.last_action_text = f"SUPER:{skill_name}"
                else:
                    self.last_action_text = f"Skill:{skill_name}"
            else:
                self.last_action_text = ACTION_NAMES[act]

        if own[11] == DIZZY_MOTION:
            self.pad_queue.clear()
            self.hold_ticks_left = 0
            f0 = self.round_frame - STEP_FRAMES
            out_pads = [_live_dizzy_mash_pad(f0 + k, self.decision_freq) for k in range(STEP_FRAMES)]
            self.last_action_text = "SHAKE"
            return out_pads, self.last_action_text

        out_pads = [self.pad_queue.popleft() if self.pad_queue else 0 for _ in range(STEP_FRAMES)]
        return out_pads, self.last_action_text


def _hide_bizhawk_lua_console(pid: int, stop_evt: threading.Event, timeout_s: float = 12.0) -> None:
    """Silently hide BizHawk's Lua Console window (keeps Lua bridge running at 60fps, focuses game window)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        SW_HIDE = 0
        WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        deadline = time.perf_counter() + timeout_s
        hidden_lua = False
        focused_main = False

        while not stop_evt.is_set() and time.perf_counter() < deadline:
            lua_hwnds: list[int] = []
            main_hwnd: list[int] = []

            def cb(hwnd, _):
                wpid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
                if wpid.value == pid:
                    n = user32.GetWindowTextLengthW(hwnd)
                    if n > 0:
                        buf = ctypes.create_unicode_buffer(n + 1)
                        user32.GetWindowTextW(hwnd, buf, n + 1)
                        title = buf.value
                        if "Lua Console" in title:
                            lua_hwnds.append(int(hwnd))
                        elif ("BizHawk" in title or "Genesis" in title) and user32.IsWindowVisible(hwnd):
                            main_hwnd.append(int(hwnd))
                return True

            user32.EnumWindows(WNDENUMPROC(cb), 0)
            for h in lua_hwnds:
                if user32.IsWindowVisible(h):
                    user32.ShowWindow(h, SW_HIDE)
                hidden_lua = True
            if hidden_lua and main_hwnd and not focused_main:
                try:
                    user32.SetForegroundWindow(main_hwnd[0])
                    # Gently request English (US) keyboard layout on game window so Chinese IME doesn't hijack WASD/JKL
                    WM_INPUTLANGCHANGEREQUEST = 0x0050
                    user32.PostMessageW(main_hwnd[0], WM_INPUTLANGCHANGEREQUEST, 0, 0x04090409)
                except Exception:
                    pass
                focused_main = True
            # Keep monitoring briefly for ~0.8s after first hide in case BizHawk re-shows on script load
            if hidden_lua and focused_main and (deadline - time.perf_counter()) < (timeout_s - 2.0):
                break
            time.sleep(0.03)
    except Exception:
        pass


class LiveBattleSession:
    """Manages one live BizHawk process + TCP socket AI inference loop."""

    def __init__(
        self,
        *,
        mode: str,
        ckpt_path: Path,
        temperature: float,
        human_pause: float,
        hud_tag: str,
        rom_path: Path | None = None,
        rom_crc32: str = "",
        style_id: int = -1,
        decision_freq: int = 4,
        clean_rules: bool | None = None,
        single_lane: bool = False,
        p1_char: str = "random",   # "random" or role_id string "14".."34"
        ai_char: str = "random",   # 2P slot (1v1 / ai_vs_ai / 2v2 AI teammate)
        cp1_char: str = "random",  # 4P CP enemy 1 (slot 1)
        cp2_char: str = "random",  # 4P CP enemy 2 (slot 2)
        cp3_char: str = "random",  # 1v3 CP enemy 3 (slot 3)
        stage: str | int = "random",  # "random" or even 0..14
        human_1v3_start: bool = False,
        key_scheme: str = "wasd",
        custom_kb: dict[str, str] | None = None,
        custom_pad: dict[str, list[str]] | None = None,
        zoom: int = 3,
        sound_on: bool = True,
        hd_renderer: bool = False,
        hd_pack_dirs: list[Path] | None = None,
        char_mod_path: Path | None = None,
        compat_manual: bool = False,
        debug_hitboxes: bool = False,
        preset_key: str = "",
        record_replay: bool = True,
        min_replay_frames: int = 180,
        chromeless: bool = False,
        test_frames: int = 0,
        lang: str = "zh",
        on_status: Callable[[dict[str, Any]], None] | None = None,
        roster_seats: dict[int, SeatConfig] | None = None,
        custom_kb2: dict[str, str] | None = None,
        custom_pad_overrides: dict[int, dict[str, list[str]]] | None = None,
        connected_pads: dict[int, dict[str, Any]] | None = None,
    ) -> None:
        self.mode = mode
        self.ckpt_path = ckpt_path
        self.temperature = temperature
        self.human_pause = human_pause
        self.hud_tag = hud_tag
        self.rom_path = Path(rom_path) if rom_path is not None else ROM_PATH
        self.rom_crc32 = rom_crc32 or "default"
        self.style_id = int(style_id)
        self.decision_freq = max(4, int(decision_freq))
        self.clean_rules = clean_rules
        self.single_lane = bool(single_lane)
        self.p1_char = p1_char
        self.ai_char = ai_char
        self.cp1_char = cp1_char
        self.cp2_char = cp2_char
        self.cp3_char = cp3_char
        self.stage = stage
        self.human_1v3_start = human_1v3_start
        self.key_scheme = key_scheme
        self.custom_kb = dict(custom_kb) if custom_kb else None
        self.custom_pad = {k: list(v) for k, v in custom_pad.items()} if custom_pad else None
        self.zoom = zoom
        self.sound_on = sound_on
        self.hd_renderer = bool(hd_renderer)
        self.hd_pack_dirs = list(hd_pack_dirs) if hd_pack_dirs is not None else resolve_enabled_hd_pack_dirs()
        self.char_mod_path = Path(char_mod_path) if char_mod_path is not None else None
        self.compat_manual = bool(compat_manual)
        self.debug_hitboxes = bool(debug_hitboxes)
        self.preset_key = preset_key
        self.record_replay = bool(record_replay)
        self.min_replay_frames = max(1, int(min_replay_frames))
        self.chromeless = chromeless
        self.test_frames = test_frames
        self.lang = lang if lang in I18N else "zh"
        self.on_status = on_status
        self.roster_seats = dict(roster_seats) if roster_seats else None
        self.custom_kb2 = dict(custom_kb2) if custom_kb2 else None
        self.custom_pad_overrides = (
            {int(pi): {k: list(v) for k, v in pm.items()} for pi, pm in custom_pad_overrides.items()}
            if custom_pad_overrides else {}
        )
        self.connected_pads = connected_pads

        self._stop_evt = threading.Event()
        self._thread: threading.Thread | None = None
        self._proc: subprocess.Popen[bytes] | None = None
        self._server: socket.socket | None = None
        self._conn: socket.socket | None = None
        self._live_keys_path: Path | None = None
        self.saved_replays: list[str] = []
        self.summary: dict[str, Any] = {}
        self.error: str | None = None

    def push_live_controls(
        self,
        *,
        custom_kb: dict[str, str],
        custom_kb2: dict[str, str],
        custom_pad: dict[str, list[str]],
        custom_pad_overrides: dict[int, dict[str, list[str]]],
        slot_devs: list[str] | None = None,
    ) -> bool:
        """Atomically push updated KB1/KB2/Gamepad bindings to a running HD client window."""
        path = self._live_keys_path
        if path is None:
            return False
        lines: list[str] = []
        active_kb1 = {**KB_PRESET_WASD, **(custom_kb or {})}
        active_kb2 = {**KB2_PRESET_NUMPAD, **(custom_kb2 or {})}
        active_pad = custom_pad if custom_pad else PAD_PRESET_DEFAULT
        for act_k, key_tok in active_kb1.items():
            lines.append(f"kb1_{act_k}={key_tok}")
        for act_k, key_tok in active_kb2.items():
            lines.append(f"kb2_{act_k}={key_tok}")
        for act_k, toks in active_pad.items():
            if toks:
                lines.append(f"pad_{act_k}={'|'.join(toks)}")
        for pi, ov_map in (custom_pad_overrides or {}).items():
            if 0 <= int(pi) <= 3 and isinstance(ov_map, dict):
                for act_k, toks in ov_map.items():
                    if toks:
                        lines.append(f"pad{int(pi)}_{act_k}={'|'.join(toks)}")
        if slot_devs and len(slot_devs) == 4:
            for si in range(4):
                lines.append(f"slot_dev_{si}={slot_devs[si]}")
        try:
            tmp = path.with_suffix(".txt.tmp")
            tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
            os.replace(tmp, path)
            return True
        except Exception as exc:
            _console(f"[Warn] push_live_controls failed: {exc}")
            return False

    def _emit(self, info: dict[str, Any]) -> None:
        if self.on_status is not None:
            try:
                self.on_status(info)
            except Exception:
                pass

    @staticmethod
    def _send(conn: socket.socket, payload: dict[str, Any]) -> None:
        data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        conn.sendall(str(len(data)).encode("ascii") + b" " + data)

    @staticmethod
    def _recv(reader) -> dict[str, Any] | None:
        header = bytearray()
        while True:
            ch = reader.read(1)
            if not ch:
                return None
            if ch == b" ":
                break
            header += ch
            if len(header) > 20:
                raise RuntimeError(f"Bad socket header: {header!r}")
        size = int(header)
        body = reader.read(size)
        if not body or len(body) != size:
            return None
        return json.loads(body.decode("utf-8"))

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def wait(self, timeout: float | None = None) -> None:
        if self._thread is not None:
            self._thread.join(timeout=timeout)

    def stop(self) -> None:
        self._stop_evt.set()
        for obj in (self._conn, self._server):
            if obj is not None:
                try:
                    obj.close()
                except Exception:
                    pass
        if self._proc is not None and self._proc.poll() is None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=3)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass

    def _run(self) -> None:
        try:
            use_flex = self.roster_seats is not None
            multi_rt: MultiSeatAIRuntime | None = None
            model: Any = None
            model_kind = "none"
            load_ms = 0.0

            if use_flex:
                active_slots = MODE_ACTIVE_SLOTS.get(self.mode, (0, 3))
                need_ai_backend = any(
                    self.roster_seats.get(s) is not None and self.roster_seats[s].brain_kind == "ai"
                    for s in active_slots
                )
                # Compute toggle port: first AI port, else port 2 (or 1)
                flex_ai_ports = [False, False, False, False]
                for s in active_slots:
                    sc = self.roster_seats.get(s)
                    pp = seat_to_pad_port(self.mode, s)
                    if sc is not None and sc.brain_kind == "ai" and 0 <= pp < 4:
                        flex_ai_ports[pp] = True
                toggle_port = next((p + 1 for p in range(4) if flex_ai_ports[p]), 2)
                if need_ai_backend:
                    if not _BACKEND_LOADED:
                        self._emit({"state": "loading", "text": tr(self.lang, "sess_init")})
                    ensure_ai_backend()
                    self._emit({"state": "loading", "text": tr(self.lang, "sess_load")})
                else:
                    if not _BACKEND_LOADED:
                        ensure_ai_backend()
                multi_rt = MultiSeatAIRuntime(
                    root=ROOT,
                    mode=self.mode,
                    seats=self.roster_seats,
                    preset_map=PRESET_MAP,
                    load_model_fn=load_ai_model,
                    agent_cls=LiveAIAgent,
                    single_lane=self.single_lane,
                    toggle_port=toggle_port,
                )
                load_ms = multi_rt.load_ms
                model_kind = multi_rt.primary_model_kind
                if multi_rt.primary_ckpt_path is not None:
                    self.ckpt_path = multi_rt.primary_ckpt_path
                _console(f"[Launch] Multi-seat roster ready ({load_ms:.0f}ms, ai_ports={flex_ai_ports}), starting emulator...")
            else:
                if not _BACKEND_LOADED:
                    self._emit({"state": "loading", "text": tr(self.lang, "sess_init")})
                ensure_ai_backend()
                self._emit({"state": "loading", "text": tr(self.lang, "sess_load")})
                _console(f"[Launch] Loading model: {self.ckpt_path.name}")
                t_load = time.perf_counter()
                model, model_kind = load_ai_model(self.ckpt_path)
                load_ms = (time.perf_counter() - t_load) * 1000.0
                _console(f"[Launch] Model loaded ({load_ms:.0f}ms), starting emulator...")

            if not self.rom_path.exists():
                raise FileNotFoundError(tr(self.lang, "rom_err_notfound", path=self.rom_path))

            use_hd_client = self.hd_renderer and _has_hd_client()

            slot_brains = ["none", "none", "none", "none"]
            slot_teams = list(MODE_DEFAULT_TEAMS.get(self.mode, (1, 0, 0, 4)))
            slot_devs = ["none", "none", "none", "none"]
            slot_ctrls = [0, 0, 0, 0]
            slot_badges = ["AI", "AI", "AI", "AI"]
            ai_ports_init = [False, False, False, False]
            rom_diff = 6

            raw_seat_specs: dict[int, str] = {}
            if use_flex:
                assert self.roster_seats is not None and multi_rt is not None
                active_slots = MODE_ACTIVE_SLOTS.get(self.mode, (0, 3))
                pads_now = self.connected_pads if self.connected_pads is not None else MultiGamepadPoller().poll_all(self.lang)
                resolved_devs, _ = resolve_seat_devices(self.mode, self.roster_seats, pads_now)
                rom_diff = compute_rom_difficulty(self.mode, self.roster_seats)
                chars_by_slot = [0, 0, 0, 0]
                for s in active_slots:
                    sc = self.roster_seats.get(s) or SeatConfig(s)
                    raw_seat_specs[s] = str(sc.char_id or "random").strip()
                    chars_by_slot[s] = char_spec_to_rom_idx(sc.char_id)
                    slot_brains[s] = sc.brain_kind
                    slot_badges[s] = multi_rt.badge_by_slot.get(s, sc.short_badge)
                    pp = seat_to_pad_port(self.mode, s)
                    if sc.brain_kind == "human":
                        slot_devs[s] = resolved_devs.get(s, "kb1")
                        slot_ctrls[s] = (pp + 1) if pp >= 0 else 0
                    elif sc.brain_kind == "ai":
                        slot_devs[s] = "none"
                        slot_ctrls[s] = (pp + 1) if pp >= 0 else 0
                        if 0 <= pp < 4:
                            ai_ports_init[pp] = True
                    else:
                        slot_devs[s] = "none"
                        slot_ctrls[s] = 0
                s0, s1, s2, s3 = chars_by_slot
                ai_p1, ai_p2 = ai_ports_init[0], ai_ports_init[1]
                ai_badges_used = [slot_badges[s] for s in active_slots if slot_brains[s] == "ai"]
                ai_badge = ai_badges_used[0] if ai_badges_used else ("CP" if any(b == "rom_cpu" for b in slot_brains) else "VS")
            else:
                ai_p1 = (self.mode == "1v3" and not self.human_1v3_start) or (self.mode == "ai_vs_ai")
                ai_p2 = self.mode in ("1v1", "2v2", "ai_vs_ai")
                ai_ports_init = [ai_p1, ai_p2, False, False]
                toggle_port = 1 if self.mode in ("1v3", "ai_vs_ai") else 2

                raw_seat_specs[0] = str(self.p1_char or "random").strip()
                s0 = char_spec_to_rom_idx(self.p1_char)
                if self.mode in ("1v1", "ai_vs_ai"):
                    raw_seat_specs[3] = str(self.ai_char or "random").strip()
                    s1, s2, s3 = 0, 0, char_spec_to_rom_idx(self.ai_char)
                elif self.mode == "2v2":
                    raw_seat_specs[1] = str(self.cp1_char or "random").strip()
                    raw_seat_specs[2] = str(self.cp2_char or "random").strip()
                    raw_seat_specs[3] = str(self.ai_char or "random").strip()
                    s1 = char_spec_to_rom_idx(self.cp1_char)
                    s2 = char_spec_to_rom_idx(self.cp2_char)
                    s3 = char_spec_to_rom_idx(self.ai_char)
                else:  # 1v3
                    raw_seat_specs[1] = str(self.cp1_char or "random").strip()
                    raw_seat_specs[2] = str(self.cp2_char or "random").strip()
                    raw_seat_specs[3] = str(self.cp3_char or "random").strip()
                    s1 = char_spec_to_rom_idx(self.cp1_char)
                    s2 = char_spec_to_rom_idx(self.cp2_char)
                    s3 = char_spec_to_rom_idx(self.cp3_char)
                ai_badge = BRAIN_INFO.get(self.preset_key, ("", "", "", ""))[3] or infer_ai_badge(self.ckpt_path, self.mode)
                if ai_badge == "V3.0":
                    _f2t = {4: "V3.0S", 8: "V3.0A", 12: "V3.0B", 16: "V3.0C"}
                    ai_badge = _f2t.get(int(self.decision_freq or 0), "V3.0")
                elif ai_badge == "V2.8":
                    _f2t = {4: "V2.8S", 8: "V2.8A", 12: "V2.8B", 16: "V2.8C"}
                    ai_badge = _f2t.get(int(self.decision_freq or 0), "V2.8")
                elif ai_badge == "V2.7":
                    _f2t = {4: "V2.7S", 8: "V2.7A", 12: "V2.7B", 16: "V2.7C"}
                    ai_badge = _f2t.get(int(self.decision_freq or 0), "V2.7")
            runtime_stage_mod_dir: Path | None = None
            runtime_stage_mod_cfg: dict[str, Any] | None = None
            raw_st_spec = str(self.stage or "random").strip()
            if raw_st_spec.lower().startswith("stage_mod:") or raw_st_spec.lower().endswith(".yyhstage"):
                sm_p = resolve_stage_mod_path(raw_st_spec)
                if sm_p is not None and sm_p.is_file():
                    runtime_stage_mod_dir, runtime_stage_mod_cfg = extract_stage_mod_for_runtime(sm_p)
                    bs_id = int(runtime_stage_mod_cfg.get("base_stage_id", 6))
                    stage_val = bs_id if bs_id in VALID_STAGE_IDS else 6
                else:
                    stage_val = -1
            else:
                stage_val = stage_spec_to_rom_val(self.stage)

            # Dynamic Free-Slot Multi-Mod Allocation (0 vanilla fighter displacement! Up to 4 simultaneous Mods!)
            runtime_mod_patch: Path | None = None
            active_char_mods_meta: list[dict[str, Any]] = []
            live_mod_hud_names: dict[int, str] = {}
            live_mod_hud_ids: dict[int, str] = {}
            def _live_hud_label(mp: Path) -> str:
                import zipfile as _zf
                try:
                    with _zf.ZipFile(mp, "r") as zf:
                        prof = json.loads(zf.read("character.json").decode("utf-8")).get("profile", {})
                        lbl = str(prof.get("kanji") or "").strip()
                        if not lbl:
                            raw_n = str(prof.get("name") or mp.stem).strip()
                            lbl = raw_n.split("(")[0].split("·")[0].strip()[:4]
                        return lbl
                except Exception:
                    return mp.stem[:4]

            has_explicit_seat_mod = any(sp.lower().startswith("mod:") for sp in raw_seat_specs.values())
            if has_explicit_seat_mod:
                from character_studio.mod_patcher import allocate_match_slots

                alloc = allocate_match_slots(raw_seat_specs)
                mod_assignments: list[tuple[int, Path]] = []
                for mid, borrowed_slot in alloc["mod_to_slot"].items():
                    mp = resolve_char_mod_path(mid)
                    if mp is None or not mp.is_file():
                        raise FileNotFoundError(f"找不到角色 Mod 文件: {mid}（请检查 char_mods/ 目录）")
                    mod_assignments.append((borrowed_slot, mp))
                    active_char_mods_meta.append({"slot": borrowed_slot, "mod_id": mid, "filename": mp.name})
                    live_mod_hud_names[borrowed_slot + 1] = _live_hud_label(mp)
                    live_mod_hud_ids[borrowed_slot + 1] = str(mid)
                if len(mod_assignments) >= 2 and not use_hd_client:
                    raise RuntimeError(
                        "同时上场 2~4 个不同角色 Mod 需要开启 HD-2D 渲染引擎（用于 4MB 内存动态扩容）；"
                        "经典 BizHawk 模式支持单场挂载 1 个角色 Mod（可双人对镜像）。"
                    )
                seat_map = alloc["seat_rom_idx"]
                if 0 in seat_map:
                    s0 = seat_map[0]
                if 1 in seat_map:
                    s1 = seat_map[1]
                if 2 in seat_map:
                    s2 = seat_map[2]
                if 3 in seat_map:
                    s3 = seat_map[3]
                runtime_mod_patch = prepare_runtime_multi_mod_patch(
                    mod_assignments, alloc["used_vanilla_slots"], self.rom_path, self.rom_crc32
                )
            elif self.char_mod_path is not None:
                # Legacy explicit --char-mod CLI compatibility (auto-pins to vanilla_slot for Vanilla Skill Mods!)
                from character_studio.mod_patcher import _peek_mod_vanilla_slot
                cli_slot = _peek_mod_vanilla_slot(self.char_mod_path.stem, mods_root=self.char_mod_path.parent)
                eff_slot = cli_slot if cli_slot is not None else 3
                runtime_mod_patch = prepare_runtime_char_mod_patch(
                    self.char_mod_path, self.rom_path, self.rom_crc32, target_slot=eff_slot
                )
                active_char_mods_meta.append({"slot": eff_slot, "mod_id": self.char_mod_path.stem, "filename": self.char_mod_path.name})
                live_mod_hud_names[eff_slot + 1] = _live_hud_label(self.char_mod_path)
                live_mod_hud_ids[eff_slot + 1] = self.char_mod_path.stem

            LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            log_fh = LOG_PATH.open("w", encoding="utf-8")

            def plog(line: str) -> None:
                try:
                    log_fh.write(f"[{time.strftime('%H:%M:%S')}] {line}\n")
                    log_fh.flush()
                except Exception:
                    pass

            plog(
                f"session start mode={self.mode} flex={use_flex} hd={use_hd_client} ckpt={self.ckpt_path.name} kind={model_kind} "
                f"rom={self.rom_path.name} crc={self.rom_crc32} compat={self.compat_manual} "
                f"slots=({s0},{s1},{s2},{s3}) mods={active_char_mods_meta} brains={slot_brains} devs={slot_devs} teams={slot_teams} diff={rom_diff} stage={stage_val}"
            )

            enable_replay = self.record_replay

            # Bind local TCP socket server
            server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            server.bind(("127.0.0.1", 0))
            server.listen(1)
            server.settimeout(35.0)
            self._server = server
            port = server.getsockname()[1]

            self._emit({
                "state": "launching",
                "text": tr(self.lang, "sess_launching", badge=ai_badge),
            })

            if use_hd_client:
                # Resolve active keyboard (KB1 + KB2) & gamepad bindings to pass directly into yyh_hd.dll
                if self.key_scheme == "arrows":
                    active_kb1 = dict(KB_PRESET_ARROWS)
                elif self.key_scheme == "custom" and self.custom_kb:
                    active_kb1 = {**KB_PRESET_WASD, **self.custom_kb}
                else:
                    active_kb1 = dict(KB_PRESET_WASD)
                active_kb2 = {**KB2_PRESET_NUMPAD, **(self.custom_kb2 or {})}
                active_pad = self.custom_pad if self.custom_pad else PAD_PRESET_DEFAULT

                crc_tag = (self.rom_crc32 or "default").upper()
                hd_state_dir = HD_STATES_DIR / crc_tag
                hd_state_dir.mkdir(parents=True, exist_ok=True)
                hd_cfg_path = Path(tempfile.gettempdir()) / "yyh_hd_ai_cfg.txt"
                live_keys_path = Path(tempfile.gettempdir()) / f"yyh_hd_live_keys_{port}.txt"
                self._live_keys_path = live_keys_path
                cfg_lines = [
                    f"port={port}",
                    f"rom={self.rom_path.resolve()}",
                    f"state_dir={hd_state_dir.resolve()}",
                    f"live_keys_file={live_keys_path.resolve()}",
                    f"mode={self.mode}",
                    f"ai_p1={1 if ai_p1 else 0}",
                    f"ai_p2={1 if ai_p2 else 0}",
                    f"toggle_port={toggle_port}",
                    f"sound_on={1 if self.sound_on else 0}",
                    f"compat_manual={1 if self.compat_manual else 0}",
                    f"debug_hitboxes={1 if self.debug_hitboxes else 0}",
                    f"record_replay={1 if enable_replay else 0}",
                    "rec_ports=4",
                    f"chromeless={1 if self.chromeless else 0}",
                    f"test_frames={int(self.test_frames)}",
                    f"zoom={int(self.zoom)}",
                    f"s0={int(s0)}",
                    f"s1={int(s1)}",
                    f"s2={int(s2)}",
                    f"s3={int(s3)}",
                    f"stage={int(stage_val)}",
                    f"seed={random.randint(1, 2_000_000)}",
                    f"hud_label={self.mode.upper()} {ai_badge}",
                    f"ai_badge={ai_badge}",
                    f"lang={self.lang}",
                    f"duel_ai_badge={(multi_rt.duel_badge if (use_flex and multi_rt is not None) else ai_badge)}",
                    f"crowd_ai_badge={(multi_rt.crowd_badge if (use_flex and multi_rt is not None) else ('V1.5' if (ROOT / 'models/v50_crowd.onnx').exists() else ai_badge))}",
                ]
                if use_flex:
                    cfg_lines.append("flexible_roster=1")
                    cfg_lines.append(f"rom_diff={int(rom_diff)}")
                    for si in range(4):
                        cfg_lines.append(f"slot_brain_{si}={slot_brains[si]}")
                        cfg_lines.append(f"slot_team_{si}={int(slot_teams[si])}")
                        cfg_lines.append(f"slot_dev_{si}={slot_devs[si]}")
                        cfg_lines.append(f"slot_badge_{si}={slot_badges[si]}")
                if self.hd_pack_dirs:
                    cfg_lines.append("hd_packs=" + ";".join(str(Path(p).resolve()) for p in self.hd_pack_dirs))
                if runtime_stage_mod_dir is not None:
                    cfg_lines.append(f"stage_mod={runtime_stage_mod_dir.resolve()}")
                if runtime_mod_patch is not None:
                    cfg_lines.append(f"mod_patch={runtime_mod_patch.resolve()}")
                for mslot1, mlabel in sorted(live_mod_hud_names.items()):
                    if mlabel:
                        cfg_lines.append(f"mod_name_{mslot1}={mlabel}")
                for mslot1, mid_val in sorted(live_mod_hud_ids.items()):
                    if mid_val:
                        cfg_lines.append(f"mod_id_{mslot1}={mid_val}")
                for act_k, key_tok in active_kb1.items():
                    cfg_lines.append(f"kb1_{act_k}={key_tok}")
                for act_k, key_tok in active_kb2.items():
                    cfg_lines.append(f"kb2_{act_k}={key_tok}")
                for act_k, toks in active_pad.items():
                    if toks:
                        cfg_lines.append(f"pad_{act_k}={'|'.join(toks)}")
                for pi, ov_map in self.custom_pad_overrides.items():
                    if 0 <= int(pi) <= 3 and isinstance(ov_map, dict):
                        for act_k, toks in ov_map.items():
                            if toks:
                                cfg_lines.append(f"pad{int(pi)}_{act_k}={'|'.join(toks)}")
                hd_cfg_path.write_text("\n".join(cfg_lines) + "\n", encoding="utf-8")

                _console(
                    f"[Launch] Starting Procedural/Modular HD-2D OpenGL 3.3 client -> "
                    f"{HD_CLIENT_DLL.name if HD_CLIENT_DLL.exists() else HD_CLIENT_EXE.name} "
                    f"(packs={len(self.hd_pack_dirs)}, flex={use_flex})"
                )
                self._proc = _spawn_hd_client(hd_cfg_path)
            else:
                # Classic BizHawk path (100% preserved + flexible roster support!)
                cfg_path = build_play_config(
                    key_scheme=self.key_scheme,
                    custom_kb=self.custom_kb,
                    custom_kb2=self.custom_kb2,
                    custom_pad=self.custom_pad,
                    zoom=self.zoom,
                    sound_on=self.sound_on,
                    preserve_user_gamepad=True,
                )
                st_mode_key = "2v2" if self.mode == "ffa" else self.mode
                build_state_s = "" if self.compat_manual else stage_builder_savestate(
                    st_mode_key, rom_path=self.rom_path, rom_crc32=self.rom_crc32, on_status=self._emit, lang=self.lang,
                )
                write_lua_cfg(
                    mode=self.mode,
                    ai_p1=ai_p1,
                    ai_p2=ai_p2,
                    toggle_port=toggle_port,
                    sound_on=self.sound_on,
                    s0=s0,
                    s1=s1,
                    s2=s2,
                    s3=s3,
                    stage=stage_val,
                    seed=random.randint(1, 2_000_000),
                    test_frames=self.test_frames,
                    hud_label=f"{self.mode.upper()} {ai_badge}",
                    ai_badge=ai_badge,
                    build_state=build_state_s,
                    compat_manual=self.compat_manual,
                    debug_hitboxes=self.debug_hitboxes,
                    record_replay=enable_replay,
                    mod_patch=(str(runtime_mod_patch.resolve()).replace("\\", "/") if runtime_mod_patch is not None else ""),
                    flexible_roster=use_flex,
                    rec_ports=(4 if use_flex else 2),
                    rom_diff=rom_diff,
                    slot_brains=slot_brains,
                    slot_teams=slot_teams,
                    slot_ctrls=slot_ctrls,
                    ai_ports=ai_ports_init,
                )
                ascii_rom = stage_ascii_rom(self.rom_path, self.rom_crc32)
                ascii_lua = stage_ascii_lua()
                cmd = [
                    str(EMULATOR),
                    f"--config={cfg_path}",
                    "--socket-ip=127.0.0.1",
                    f"--socket-port={port}",
                    f"--lua={ascii_lua}",
                ]
                if self.chromeless:
                    cmd.append("--chromeless")
                cmd.append(str(ascii_rom))
                self._proc = subprocess.Popen(cmd, cwd=str(ROOT))
                if not self.chromeless:
                    threading.Thread(
                        target=_hide_bizhawk_lua_console,
                        args=(self._proc.pid, self._stop_evt),
                        daemon=True,
                    ).start()
            conn, _ = server.accept()
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            conn.settimeout(None)
            self._conn = conn
            reader = conn.makefile("rb")

            agent_p1: Any = None
            agent_p2: Any = None
            if not use_flex:
                agent_p1 = LiveAIAgent(
                    model,
                    target_slot=0,
                    temperature=self.temperature,
                    human_pause=self.human_pause,
                    style_id=self.style_id,
                    clean_rules=self.clean_rules,
                    single_lane=self.single_lane,
                    decision_freq=self.decision_freq,
                    seed=int(time.time() * 1000) & 0x7FFFFFFF,
                )
                agent_p2 = LiveAIAgent(
                    model,
                    target_slot=3,
                    temperature=self.temperature,
                    human_pause=self.human_pause,
                    style_id=self.style_id,
                    clean_rules=self.clean_rules,
                    single_lane=self.single_lane,
                    decision_freq=self.decision_freq,
                    seed=(int(time.time() * 1000) + 1337) & 0x7FFFFFFF,
                )
                agent_p1.pick_style()
                agent_p2.pick_style(avoid=agent_p1.active_style if (self.mode == "ai_vs_ai" and self.style_id < 0) else None)

            recorder = MatchReplayRecorder(
                preset_key=self.preset_key,
                ai_badge=ai_badge,
                model_name=self.ckpt_path.name if self.ckpt_path.exists() else "none",
                model_sha8=_file_sha256_prefix(self.ckpt_path) if self.ckpt_path.exists() else "",
                rom_crc32=self.rom_crc32,
                rom_name=self.rom_path.name,
                min_frames=self.min_replay_frames,
            )

            def _get_style_tags() -> tuple[str, str]:
                if use_flex and multi_rt is not None:
                    a0 = multi_rt.agents_by_port.get(0)
                    a1 = multi_rt.agents_by_port.get(1)
                    return (a0.active_style_tag if a0 else ""), (a1.active_style_tag if a1 else "")
                return (agent_p1.active_style_tag if agent_p1 else ""), (agent_p2.active_style_tag if agent_p2 else "")

            def _finalize_replay(end_fighters_raw: list[list[int]] | None, reason: str) -> Path | None:
                if not recorder.active:
                    return None
                st1, st2 = _get_style_tags()
                saved = recorder.finish_and_save(
                    end_fighters=end_fighters_raw,
                    reason=reason,
                    p1_style=st1,
                    p2_style=st2,
                )
                if saved is not None:
                    self.saved_replays.append(str(saved))
                    plog(f"replay saved={saved.name} reason={reason}")
                return saved

            latencies_ms: list[float] = []
            max_dmg_dealt = 0
            start_hps: dict[int, int] = {}
            last_emit_ts = 0.0
            last_fighters_info: list[str] = []

            self._emit({
                "state": "running",
                "text": tr(self.lang, "sess_running", badge=ai_badge),
                "ai_badge": ai_badge,
            })

            while not self._stop_evt.is_set():
                try:
                    msg = self._recv(reader)
                except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, OSError):
                    break
                if msg is None:
                    break
                mtype = msg.get("type")
                if mtype == "hello":
                    self._send(conn, {"ok": True})
                    continue
                if mtype == "match_start":
                    if recorder.active:
                        _finalize_replay(None, "interrupted")
                    if enable_replay:
                        anchor = str(msg.get("anchor", "direct_build"))
                        start_state_b64 = ""
                        sf = str(msg.get("state_file", "") or "").strip()
                        if anchor in ("savestate", "gpgx_savestate") and sf:
                            sf_path = Path(sf)
                            try:
                                if sf_path.exists():
                                    start_state_b64 = base64.b64encode(sf_path.read_bytes()).decode("ascii")
                                    sf_path.unlink(missing_ok=True)
                            except Exception as exc:
                                plog(f"warn: failed reading auto start state {sf}: {exc}")
                        if anchor in ("savestate", "gpgx_savestate"):
                            if use_flex and multi_rt is not None:
                                multi_rt.reset_all()
                            else:
                                agent_p1.reset()
                                agent_p2.reset(avoid_style=agent_p1.active_style if (self.mode == "ai_vs_ai" and self.style_id < 0) else None)
                            start_hps.clear()
                        recorder.start_match(
                            mode=str(msg.get("mode", self.mode)),
                            slots=list(msg.get("slots", [0, 0, 0, 0])),
                            teams=msg.get("teams"),
                            stage=int(msg.get("stage", 0)),
                            ai_p1=bool(msg.get("ai_p1", ai_p1)),
                            ai_p2=bool(msg.get("ai_p2", ai_p2)),
                            anchor=anchor,
                            start_state_b64=start_state_b64,
                            flexible_roster=bool(msg.get("flexible_roster", use_flex)),
                            rec_ports=int(msg.get("rec_ports", 4 if (use_flex or use_hd_client) else 2)),
                            rom_diff=int(msg.get("rom_diff", rom_diff)),
                            slot_brains=msg.get("slot_brains") or slot_brains,
                            slot_badges=msg.get("slot_badges") or slot_badges,
                            ai_ports=msg.get("ai_ports") or ai_ports_init,
                            char_mod=(self.char_mod_path.name if self.char_mod_path is not None else ""),
                            char_mods=active_char_mods_meta,
                        )
                        plog(
                            f"match_start anchor={anchor} mode={recorder.mode} flex={recorder.flexible_roster} "
                            f"ports={recorder.rec_ports} slots={recorder.slots} teams={recorder.teams} "
                            f"diff={recorder.rom_diff} stage={recorder.stage}"
                        )
                    self._send(conn, {"ok": True})
                    continue
                if mtype == "rec_chunk":
                    recorder.append_frames(msg.get("rec"))
                    self._send(conn, {"ok": True})
                    continue
                if mtype == "reset":
                    recorder.append_frames(msg.get("rec"))
                    saved_p = _finalize_replay(msg.get("fighters"), str(msg.get("reason", "round_end")))
                    if use_flex and multi_rt is not None:
                        decs, sks, sups = multi_rt.total_stats()
                        plog(f"round reset flex dec={decs} skills={sks} supers={sups}")
                        multi_rt.reset_all()
                    else:
                        plog(f"round reset p1_dec={agent_p1.decisions} p2_dec={agent_p2.decisions} skills={agent_p1.skills_cast + agent_p2.skills_cast} supers={agent_p1.supers_cast + agent_p2.supers_cast}")
                        agent_p1.reset()
                        agent_p2.reset(avoid_style=agent_p1.active_style if (self.mode == "ai_vs_ai" and self.style_id < 0) else None)
                    start_hps.clear()
                    self._send(conn, {"ok": True})
                    if saved_p is not None:
                        self._emit({"state": "menu", "text": tr(self.lang, "sess_reset_saved", fname=saved_p.name)})
                    else:
                        self._emit({"state": "menu", "text": tr(self.lang, "sess_reset")})
                    continue
                if mtype == "done":
                    recorder.append_frames(msg.get("rec"))
                    _finalize_replay(msg.get("fighters"), "done")
                    self._send(conn, {"ok": True})
                    break
                if mtype == "step":
                    t0 = time.perf_counter()
                    recorder.append_frames(msg.get("rec"))
                    recorder.update_last_fighters(msg.get("fighters"))
                    fighters, objects = decode_snapshot(msg)
                    for f in fighters:
                        start_hps.setdefault(f[0], f[3])
                    cur_dmg = sum(max(0, start_hps.get(f[0], MAX_HP) - max(0, f[3])) for f in fighters)
                    if cur_dmg > max_dmg_dealt:
                        max_dmg_dealt = cur_dmg

                    if use_flex and multi_rt is not None:
                        ai_flags = msg.get("ai_ports")
                        if not isinstance(ai_flags, list) or len(ai_flags) < 4:
                            ai_flags = [bool(msg.get("ai_p1")), bool(msg.get("ai_p2")), False, False]
                        port_slots_raw = msg.get("port_slots")
                        port_slots = port_slots_raw if isinstance(port_slots_raw, list) else None
                        vanilla_menu = bool(msg.get("vanilla_menu", False))
                        pads_dict, act_tags, dec_meta = multi_rt.step(
                            ai_flags,
                            fighters,
                            objects,
                            port_slots=port_slots,
                            vanilla_menu=vanilla_menu,
                        )
                        p1_act, p1_top3 = dec_meta.get(0, (None, None))
                        p2_act, p2_top3 = dec_meta.get(1, (None, None))
                        recorder.append_decision(fighters, p1_act, p1_top3, p2_act, p2_top3)
                        dt_ms = (time.perf_counter() - t0) * 1000.0
                        latencies_ms.append(dt_ms)
                        hud_str = f"{self.hud_tag} {' '.join(act_tags)}".strip()
                        self._send(conn, {**pads_dict, "hud": hud_str})
                        tot_dec, tot_sk, tot_sup = multi_rt.total_stats()
                    else:
                        p1_pads = [0, 0, 0, 0]
                        p2_pads = [0, 0, 0, 0]
                        p1_act = None
                        p1_top3 = None
                        p2_act = None
                        p2_top3 = None
                        act_tags = []
                        port_slots_raw = msg.get("port_slots")
                        if isinstance(port_slots_raw, list) and len(port_slots_raw) >= 2:
                            if msg.get("ai_p1") and 0 <= int(port_slots_raw[0]) <= 3 and agent_p1.target_slot != int(port_slots_raw[0]):
                                agent_p1.target_slot = int(port_slots_raw[0])
                                agent_p1.reset()
                            if msg.get("ai_p2") and 0 <= int(port_slots_raw[1]) <= 3 and agent_p2.target_slot != int(port_slots_raw[1]):
                                agent_p2.target_slot = int(port_slots_raw[1])
                                agent_p2.reset()

                        if msg.get("ai_p1"):
                            p1_pads, tag1 = agent_p1.decide(fighters, objects)
                            p1_act = int(agent_p1.prev_action)
                            p1_top3 = [list(x) for x in agent_p1.last_top3]
                            st1 = f"[{agent_p1.active_style_tag}]" if agent_p1.active_style_tag else ""
                            if tag1 or st1:
                                act_tags.append(f"P1{st1}:{tag1}")
                        if msg.get("ai_p2"):
                            p2_pads, tag2 = agent_p2.decide(fighters, objects)
                            p2_act = int(agent_p2.prev_action)
                            p2_top3 = [list(x) for x in agent_p2.last_top3]
                            st2 = f"[{agent_p2.active_style_tag}]" if agent_p2.active_style_tag else ""
                            if tag2 or st2:
                                act_tags.append(f"P2{st2}:{tag2}")

                        recorder.append_decision(fighters, p1_act, p1_top3, p2_act, p2_top3)

                        dt_ms = (time.perf_counter() - t0) * 1000.0
                        latencies_ms.append(dt_ms)
                        hud_str = f"{self.hud_tag} {' '.join(act_tags)}".strip()
                        self._send(conn, {"p1": p1_pads, "p2": p2_pads, "hud": hud_str})
                        tot_dec = agent_p1.decisions + agent_p2.decisions
                        tot_sk = agent_p1.skills_cast + agent_p2.skills_cast
                        tot_sup = agent_p1.supers_cast + agent_p2.supers_cast

                    now = time.monotonic()
                    if now - last_emit_ts >= 0.25:
                        last_emit_ts = now
                        f_desc = []
                        for f in fighters:
                            nm = get_char_name(f[1], self.lang)
                            f_desc.append(f"T{f[2]} {nm} HP:{max(0, f[3]):3d} SP:{f[4]:3d}")
                        last_fighters_info = f_desc
                        avg_ms = float(np.mean(latencies_ms[-60:])) if latencies_ms else 0.0
                        self._emit({
                            "state": "battle",
                            "text": tr(self.lang, "sess_battle", badge=ai_badge),
                            "ai_badge": ai_badge,
                            "fighters": f_desc,
                            "avg_ms": avg_ms,
                            "decisions": tot_dec,
                            "skills": tot_sk,
                            "supers": tot_sup,
                        })

            _finalize_replay(None, "closed")

            if use_flex and multi_rt is not None:
                decs, sks, sups = multi_rt.total_stats()
                self.summary = {
                    "mode": self.mode,
                    "flexible_roster": True,
                    "slot_brains": slot_brains,
                    "slot_teams": slot_teams,
                    "slot_devs": slot_devs,
                    "rom_diff": rom_diff,
                    **multi_rt.summary_dict(),
                    "decisions_total": decs,
                    "skills_cast": sks,
                    "supers_cast": sups,
                    "avg_latency_ms": round(float(np.mean(latencies_ms)), 3) if latencies_ms else 0.0,
                    "p95_latency_ms": round(float(np.percentile(latencies_ms, 95)), 3) if latencies_ms else 0.0,
                    "total_hp_lost": max_dmg_dealt,
                    "last_fighters": last_fighters_info,
                    "saved_replays": list(self.saved_replays),
                }
            else:
                self.summary = {
                    "mode": self.mode,
                    "model": self.ckpt_path.name,
                    "model_kind": model_kind,
                    "p1_style": agent_p1.active_style_tag or None,
                    "p2_style": agent_p2.active_style_tag or None,
                    "load_ms": round(load_ms, 1),
                    "decisions_p1": agent_p1.decisions,
                    "decisions_p2": agent_p2.decisions,
                    "decision_freq": self.decision_freq,
                    "clean_rules": agent_p2.clean_rules,
                    "single_lane": self.single_lane,
                    "dash_b_events": [agent_p1.dash_b_events, agent_p2.dash_b_events],
                    "rom_dash_b_events": [agent_p1.rom_dash_b_events, agent_p2.rom_dash_b_events],
                    "post_move_22_events": [agent_p1.post_move_22_events, agent_p2.post_move_22_events],
                    "lane_trap_throws": [agent_p1.lane_trap_throws, agent_p2.lane_trap_throws],
                    "lane_switches": [agent_p1.lane_switches, agent_p2.lane_switches],
                    "skills_cast": agent_p1.skills_cast + agent_p2.skills_cast,
                    "supers_cast": agent_p1.supers_cast + agent_p2.supers_cast,
                    "avg_latency_ms": round(float(np.mean(latencies_ms)), 3) if latencies_ms else 0.0,
                    "p95_latency_ms": round(float(np.percentile(latencies_ms, 95)), 3) if latencies_ms else 0.0,
                    "total_hp_lost": max_dmg_dealt,
                    "last_fighters": last_fighters_info,
                    "saved_replays": list(self.saved_replays),
                }
            plog(f"session end summary={json.dumps(self.summary, ensure_ascii=False)}")
            try:
                log_fh.close()
            except Exception:
                pass
        except Exception as exc:
            if not self._stop_evt.is_set():
                self.error = f"{type(exc).__name__}: {exc}"
                _console(f"[Error] Session failed: {self.error}")
                self._emit({"state": "error", "text": tr(self.lang, "sess_error", err=self.error)})
        finally:
            self.stop()
            if self._live_keys_path is not None:
                try:
                    self._live_keys_path.unlink(missing_ok=True)
                except Exception:
                    pass
                self._live_keys_path = None
            _console("[Session] Emulator closed, returning to launcher.")
            if self.saved_replays:
                self._emit({
                    "state": "stopped",
                    "text": tr(self.lang, "sess_stopped_saved", n=len(self.saved_replays)),
                })
            else:
                self._emit({"state": "stopped", "text": tr(self.lang, "sess_stopped")})


# ---- Polished Native Dark Tkinter Launcher GUI -----------------------------
def run_gui(
    *,
    default_lang: str | None = None,
    force_lang: str | None = None,
    initial_char_mod: str | None = None,
    post_update_wait: int = 0,
) -> None:
    import ctypes
    import tkinter as tk
    from tkinter import filedialog, font as tkfont, messagebox, ttk

    # Crisp DPI scaling & dedicated Windows Taskbar AppUserModelID (replaces default Python icon!)
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("YYH.MakyouToitsusen.Launcher.1")
        except Exception:
            pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

    settings = load_user_settings()
    if force_lang in I18N:
        init_lang = force_lang
    elif settings.get("lang") in I18N:
        init_lang = str(settings["lang"])
    elif default_lang in I18N:
        init_lang = default_lang
    else:
        init_lang = detect_default_lang()

    mutex_handle = _acquire_single_instance_mutex(wait_old_pid=post_update_wait)
    if mutex_handle is False:
        r_tmp = tk.Tk()
        r_tmp.withdraw()
        messagebox.showinfo(tr(init_lang, "info_already_running_title"), tr(init_lang, "info_already_running_msg"))
        r_tmp.destroy()
        return

    root = tk.Tk()
    root.title(tr(init_lang, "win_title"))

    # Apply exclusive Yu Yu Hakusho icon to Titlebar, Taskbar, Alt+Tab, and all child Toplevel dialogs!
    _win_icon_handles: list[int] = []
    _ascii_ico_path: str | None = None
    if APP_ICON_ICO.exists():
        try:
            # Stage to pure-ASCII temp path so Tcl/Tk's wm iconbitmap never trips on Chinese directory names
            staged_ico = Path(tempfile.gettempdir()) / "yyh_launcher_app_icon.ico"
            shutil.copy2(APP_ICON_ICO, staged_ico)
            _ascii_ico_path = str(staged_ico)
            root.iconbitmap(default=_ascii_ico_path)
        except Exception:
            pass
    if APP_ICON_PNG.exists():
        try:
            _app_icon_photo = tk.PhotoImage(file=str(APP_ICON_PNG))
            root._app_icon_photo = _app_icon_photo  # type: ignore[attr-defined]
            root.iconphoto(True, _app_icon_photo)
        except Exception:
            pass

    def _apply_win32_icon(win: tk.Misc) -> None:
        if sys.platform != "win32" or not APP_ICON_ICO.exists():
            return
        try:
            win.update_idletasks()
            user32 = ctypes.windll.user32
            hwnd = user32.GetParent(win.winfo_id()) or win.winfo_id()
            if not hwnd:
                return
            ico_str = str(APP_ICON_ICO)
            IMAGE_ICON = 1
            LR_LOADFROMFILE = 0x0010
            WM_SETICON = 0x0080
            ICON_SMALL = 0
            ICON_BIG = 1
            cx_big = user32.GetSystemMetrics(11) or 32
            cy_big = user32.GetSystemMetrics(12) or 32
            cx_sm = user32.GetSystemMetrics(49) or 16
            cy_sm = user32.GetSystemMetrics(50) or 16
            user32.LoadImageW.restype = ctypes.c_void_p
            user32.LoadImageW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
            user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_void_p]
            h_big = user32.LoadImageW(None, ico_str, IMAGE_ICON, cx_big, cy_big, LR_LOADFROMFILE)
            h_sm = user32.LoadImageW(None, ico_str, IMAGE_ICON, cx_sm, cy_sm, LR_LOADFROMFILE)
            if h_big:
                user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, h_big)
                _win_icon_handles.append(int(h_big))
            if h_sm:
                user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, h_sm)
                _win_icon_handles.append(int(h_sm))
        except Exception:
            pass

    root.after(10, lambda: _apply_win32_icon(root))
    BG = "#0e1420"
    HDR_BG = "#141d2f"
    CARD = "#162033"
    CARD2 = "#1f2c44"
    BORDER = "#2a3956"
    FG = "#eef3ff"
    MUTED = "#94a3b8"
    ACCENT = "#2563eb"
    ACCENT_HI = "#60a5fa"
    GOLD = "#f59e0b"
    GREEN = "#22c55e"
    GREEN_BG = "#102a22"
    GREEN_BD = "#1f6f50"
    YELLOW_BG = "#2e2411"
    YELLOW_BD = "#a16207"
    RED = "#ef4444"
    RED_BG = "#33161e"
    RED_BD = "#991b1b"

    root.configure(bg=BG)

    lang_var = tk.StringVar(value=init_lang)
    L = lambda key, **kw: tr(lang_var.get(), key, **kw)

    base_fam = "Segoe UI" if init_lang == "en" else "Microsoft YaHei UI"
    FONT_TITLE = tkfont.Font(root=root, family=base_fam, size=14, weight="bold")
    FONT_H2 = tkfont.Font(root=root, family=base_fam, size=10, weight="bold")
    FONT_BODY = tkfont.Font(root=root, family=base_fam, size=9)
    FONT_BOLD = tkfont.Font(root=root, family=base_fam, size=9, weight="bold")
    FONT_SMALL = tkfont.Font(root=root, family=base_fam, size=9)
    FONT_DOT = tkfont.Font(root=root, family=base_fam, size=11, weight="bold")
    FONT_BTN_LG = tkfont.Font(root=root, family=base_fam, size=11, weight="bold")
    FONT_BTN_MD = tkfont.Font(root=root, family=base_fam, size=10)
    FONT_BTN_MD_B = tkfont.Font(root=root, family=base_fam, size=10, weight="bold")
    FONT_PILL = tkfont.Font(root=root, family="Segoe UI", size=8, weight="bold")
    FONT_MONO = tkfont.Font(root=root, family="Consolas", size=9)
    UI_FONTS = (FONT_TITLE, FONT_H2, FONT_BODY, FONT_BOLD, FONT_SMALL, FONT_DOT, FONT_BTN_LG, FONT_BTN_MD, FONT_BTN_MD_B)

    # Fix Windows ttk.Combobox readonly white-background / unreadable-text bug permanently!
    style = ttk.Style()
    try:
        style.theme_use("clam")
    except Exception:
        pass
    style.configure(
        "Dark.TCombobox",
        fieldbackground=CARD2,
        background="#2a3a58",
        foreground=FG,
        arrowcolor=FG,
        bordercolor="#36496b",
        lightcolor="#36496b",
        darkcolor="#36496b",
        insertcolor=FG,
        padding=(7, 4),
    )
    style.map(
        "Dark.TCombobox",
        fieldbackground=[("readonly", CARD2), ("disabled", "#131b2b")],
        foreground=[("readonly", FG), ("disabled", "#64748b")],
        selectbackground=[("readonly", CARD2)],
        selectforeground=[("readonly", FG)],
        background=[("active", "#364c72"), ("pressed", ACCENT)],
        bordercolor=[("focus", ACCENT_HI), ("hover", "#4a6491")],
    )
    root.option_add("*TCombobox*Listbox.background", "#182338")
    root.option_add("*TCombobox*Listbox.foreground", FG)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
    root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")
    root.option_add("*TCombobox*Listbox.font", FONT_SMALL)

    dpi_scale = max(1.0, float(root.winfo_fpixels("1i")) / 96.0)

    style.configure(
        "Dark.Treeview",
        background=CARD,
        fieldbackground=CARD,
        foreground=FG,
        bordercolor=BORDER,
        lightcolor=BORDER,
        darkcolor=BORDER,
        rowheight=int(round(28 * dpi_scale)),
        font=FONT_SMALL,
    )
    style.map(
        "Dark.Treeview",
        background=[("selected", ACCENT)],
        foreground=[("selected", "#ffffff")],
    )
    style.configure(
        "Dark.Treeview.Heading",
        background=CARD2,
        foreground=ACCENT_HI,
        bordercolor=BORDER,
        relief="flat",
        font=FONT_BOLD,
        padding=(6, 5),
    )
    style.map(
        "Dark.Treeview.Heading",
        background=[("active", "#2a3b5c")],
        foreground=[("active", "#ffffff")],
    )
    style.configure(
        "Dark.Vertical.TScrollbar",
        background="#2a3a58",
        troughcolor=BG,
        bordercolor=BORDER,
        arrowcolor=FG,
    )

    session_holder: dict[str, LiveBattleSession | None] = {"cur": None}
    replay_proc_holder: dict[str, subprocess.Popen[bytes] | None] = {"cur": None}
    rom_state: dict[str, Any] = {"info": resolve_saved_rom(settings)}
    custom_kb_state: dict[str, str] = {
        **KB_PRESET_WASD,
        **(settings.get("custom_kb") if isinstance(settings.get("custom_kb"), dict) else {}),
    }
    custom_kb2_state: dict[str, str] = {
        **KB2_PRESET_NUMPAD,
        **(settings.get("custom_kb2") if isinstance(settings.get("custom_kb2"), dict) else {}),
    }
    raw_saved_pad = settings.get("custom_pad") if isinstance(settings.get("custom_pad"), dict) else {}
    custom_pad_state: dict[str, list[str]] = {
        k: (list(raw_saved_pad[k]) if isinstance(raw_saved_pad.get(k), list) and raw_saved_pad[k] else list(v))
        for k, v in PAD_PRESET_DEFAULT.items()
    }
    raw_pad_ov = settings.get("custom_pad_overrides") if isinstance(settings.get("custom_pad_overrides"), dict) else {}
    custom_pad_overrides_state: dict[int, dict[str, list[str]]] = {}
    for k_pi, v_pm in raw_pad_ov.items():
        try:
            pi_int = int(k_pi)
        except Exception:
            continue
        if 0 <= pi_int <= 3 and isinstance(v_pm, dict):
            custom_pad_overrides_state[pi_int] = {
                ak: list(av) for ak, av in v_pm.items() if isinstance(av, list) and av
            }

    # Flexible Per-Mode Roster State (persisted independently per mode: 1v1 / 2v2 / 1v3 / ffa)
    init_mode_raw = str(settings.get("mode", "1v1") or "1v1")
    init_preset_legacy = PRESET_ALIASES.get(str(settings.get("preset", "v22_pro")), str(settings.get("preset", "v22_pro")))
    if init_preset_legacy not in PRESET_MAP:
        init_preset_legacy = "v22_pro"
    roster_by_mode: dict[str, dict[int, SeatConfig]] = {}
    raw_roster_map = settings.get("roster_by_mode") if isinstance(settings.get("roster_by_mode"), dict) else {}
    for m_k, _, _ in MATCH_MODES:
        defs = default_seats_for_mode(m_k)
        saved_m = raw_roster_map.get(m_k) if isinstance(raw_roster_map.get(m_k), dict) else {}
        cur_m: dict[int, SeatConfig] = {}
        for sl in MODE_ACTIVE_SLOTS[m_k]:
            raw_s = saved_m.get(str(sl))
            if isinstance(raw_s, dict):
                cur_m[sl] = SeatConfig.from_dict(raw_s, sl)
            else:
                cur_m[sl] = defs[sl]
        roster_by_mode[m_k] = cur_m
    # Honor legacy preset / ai_vs_ai on first migration when roster_by_mode wasn't saved yet
    if not raw_roster_map:
        if init_mode_raw == "ai_vs_ai":
            roster_by_mode["1v1"][0].brain = init_preset_legacy
            roster_by_mode["1v1"][3].brain = init_preset_legacy
        else:
            roster_by_mode["1v1"][3].brain = init_preset_legacy

    main_pad_poller = MultiGamepadPoller()
    live_pads_state: dict[int, dict[str, Any]] = main_pad_poller.poll_all(init_lang)
    raw_enabled_packs = settings.get("enabled_hd_packs")
    enabled_hd_packs_state: list[str] = [str(x) for x in raw_enabled_packs] if isinstance(raw_enabled_packs, list) else []
    raw_hd_order = settings.get("hd_pack_order")
    hd_pack_order_state: list[str] = [str(x) for x in raw_hd_order] if isinstance(raw_hd_order, list) else []
    raw_disabled_cms = settings.get("disabled_char_mods")
    disabled_char_mods_state: list[str] = [str(x) for x in raw_disabled_cms] if isinstance(raw_disabled_cms, list) else []
    raw_disabled_sms = settings.get("disabled_stage_mods")
    disabled_stage_mods_state: list[str] = [str(x) for x in raw_disabled_sms] if isinstance(raw_disabled_sms, list) else []
    active_char_mod_state: dict[str, str] = {"id": str(initial_char_mod or settings.get("active_char_mod") or "").strip()}
    mod_subscriptions_state: list[dict[str, str]] = _get_mod_subs_mod().normalize_saved_subscriptions(
        settings.get("mod_subscriptions")
    )
    subs_feed_cache: dict[str, dict[str, Any]] = {}
    _upd_mod_init = _get_updater_mod()
    update_settings_state: dict[str, Any] = (
        _upd_mod_init.normalize_update_settings(settings.get("update"))
        if _upd_mod_init is not None
        else (dict(settings.get("update")) if isinstance(settings.get("update"), dict) else {})
    )
    update_plan_holder: dict[str, Any] = {"plan": None}
    idle_status: dict[str, Any] = {"key": "status_ready_no_rom", "kw": {}, "fg": ACCENT_HI}

    def set_idle_status(key: str, fg_color: str, **kw: Any) -> None:
        idle_status["key"] = key
        idle_status["kw"] = kw
        idle_status["fg"] = fg_color
        status_var.set(L(key, **kw))
        lbl_status.configure(fg=fg_color)

    def persist_current_settings() -> None:
        info = rom_state.get("info")
        cur_m = mode_var.get()
        cur_seats = roster_by_mode.get(cur_m, {})
        first_ai_preset = next(
            (sc.brain for sc in cur_seats.values() if sc.brain in PRESET_MAP),
            "v22_pro",
        )
        data = {
            "lang": lang_var.get(),
            "rom_path": info["path"] if info else "",
            "mode": cur_m,
            "preset": first_ai_preset,
            "single_lane": bool(single_lane_var.get()),
            "roster_by_mode": {
                mk: {str(sl): sc.to_dict() for sl, sc in smap.items()}
                for mk, smap in roster_by_mode.items()
            },
            "key_scheme": "custom",
            "custom_kb": dict(custom_kb_state),
            "custom_kb2": dict(custom_kb2_state),
            "custom_pad": {k: list(v) for k, v in custom_pad_state.items()},
            "custom_pad_overrides": {
                str(pi): {k: list(v) for k, v in pm.items()}
                for pi, pm in custom_pad_overrides_state.items()
            },
            "zoom": int(zoom_var.get()),
            "sound_on": bool(sound_var.get()),
            "hd_renderer": bool(hd_var.get()),
            "enabled_hd_packs": list(enabled_hd_packs_state),
            "hd_pack_order": list(hd_pack_order_state),
            "disabled_char_mods": list(disabled_char_mods_state),
            "disabled_stage_mods": list(disabled_stage_mods_state),
            "active_char_mod": active_char_mod_state["id"],
            "stage": stage_label_to_id.get(stage_var.get(), "random"),
            "mod_subscriptions": [dict(s) for s in mod_subscriptions_state],
            **({"update": dict(update_settings_state)} if update_settings_state else {}),
            "compat_manual": bool(compat_manual_var.get()),
            "debug_hitboxes": bool(debug_hitboxes_var.get()),
            "record_replay": bool(record_replay_var.get()),
        }
        save_user_settings(data)

    # 1. Header Bar (Title + Version Badge left; Help Guide + Language Switcher + Subtitle right)
    hdr = tk.Frame(root, bg=HDR_BG, pady=10, padx=16)
    hdr.pack(fill="x", side="top")
    hdr_title_lbl = tk.Label(hdr, text=L("hdr_title"), font=FONT_TITLE, bg=HDR_BG, fg=FG)
    hdr_title_lbl.pack(side="left")

    hdr_ver_lbl = tk.Label(
        hdr,
        text=f"v{LAUNCHER_VERSION}",
        font=FONT_PILL,
        bg="#1b2d4b",
        fg=ACCENT_HI,
        padx=7,
        pady=2,
        highlightbackground=BORDER,
        highlightthickness=1,
    )
    hdr_ver_lbl.pack(side="left", padx=(8, 0), pady=2)

    btn_update: tk.Button | None = None
    if _upd_mod_init is not None:
        btn_update = tk.Button(
            hdr,
            text=L("btn_update_check"),
            font=FONT_PILL,
            bg="#1b2d4b",
            fg=MUTED,
            activebackground=ACCENT,
            activeforeground="white",
            relief="flat",
            padx=8,
            pady=2,
            bd=0,
            cursor="hand2",
        )
        btn_update.pack(side="left", padx=(6, 0), pady=2)

    lang_pill = tk.Frame(hdr, bg=CARD2, highlightbackground=BORDER, highlightthickness=1)
    lang_pill.pack(side="right", padx=(10, 0), pady=2)
    btn_lang_zh = tk.Button(
        lang_pill,
        text="中文",
        font=FONT_PILL,
        relief="flat",
        padx=9,
        pady=2,
        bd=0,
        cursor="hand2",
    )
    btn_lang_zh.pack(side="left")
    btn_lang_en = tk.Button(
        lang_pill,
        text="EN",
        font=FONT_PILL,
        relief="flat",
        padx=9,
        pady=2,
        bd=0,
        cursor="hand2",
    )
    btn_lang_en.pack(side="left")

    btn_help = tk.Button(
        hdr,
        text=L("btn_help"),
        font=FONT_BOLD,
        bg="#1e3a5f",
        fg=GOLD,
        activebackground=ACCENT,
        activeforeground="white",
        relief="flat",
        padx=10,
        pady=2,
        cursor="hand2",
    )
    btn_help.pack(side="right", padx=(12, 0), pady=2)

    hdr_sub_lbl = tk.Label(
        hdr,
        text=L("hdr_sub"),
        font=FONT_SMALL,
        bg=HDR_BG,
        fg=GOLD,
    )
    hdr_sub_lbl.pack(side="right", pady=2)

    # 2. Persistent 3-Color ROM Status Strip (Red=Missing, Green=Verified, Yellow=Other MD ROM)
    rom_bar = tk.Frame(root, bg=RED_BG, padx=14, pady=8, highlightbackground=RED_BD, highlightthickness=1)
    rom_bar.pack(fill="x", side="top", padx=14, pady=(10, 2))

    rom_dot_lbl = tk.Label(rom_bar, text="●", font=FONT_DOT, bg=RED_BG, fg=RED)
    rom_dot_lbl.pack(side="left", padx=(0, 8))

    rom_text_var = tk.StringVar(value="")
    rom_text_lbl = tk.Label(rom_bar, textvariable=rom_text_var, font=FONT_BOLD, bg=RED_BG, fg=FG, anchor="w", justify="left")
    rom_text_lbl.pack(side="left", fill="x", expand=True)

    btn_pick_rom = tk.Button(
        rom_bar,
        text=L("btn_pick_rom"),
        font=FONT_SMALL,
        bg="#263654",
        fg=FG,
        activebackground=ACCENT,
        activeforeground="white",
        relief="flat",
        padx=12,
        pady=3,
        cursor="hand2",
    )
    btn_pick_rom.pack(side="right", padx=(10, 0))

    # 3. Bottom Action Bar (packed BOTTOM before body so Start button is ALWAYS visible!)
    bar = tk.Frame(root, bg=HDR_BG, padx=16, pady=10)
    bar.pack(fill="x", side="bottom")

    btn_start = tk.Button(
        bar,
        text=L("btn_start"),
        font=FONT_BTN_LG,
        bg=ACCENT,
        fg="white",
        activebackground="#1d4ed8",
        activeforeground="white",
        disabledforeground="#64748b",
        relief="flat",
        padx=24,
        pady=6,
        cursor="hand2",
    )
    btn_start.pack(side="left")

    btn_stop = tk.Button(
        bar,
        text=L("btn_stop"),
        font=FONT_BTN_MD,
        bg="#2d3b54",
        fg=FG,
        activebackground=RED,
        activeforeground="white",
        relief="flat",
        padx=14,
        pady=6,
        state="disabled",
        cursor="hand2",
    )
    btn_stop.pack(side="left", padx=(10, 8))

    btn_replays = tk.Button(
        bar,
        text=L("btn_replays"),
        font=FONT_BTN_MD_B,
        bg="#243452",
        fg=GOLD,
        activebackground=ACCENT,
        activeforeground="white",
        relief="flat",
        padx=14,
        pady=6,
        cursor="hand2",
    )
    btn_replays.pack(side="left")

    bar_hotkeys_lbl = tk.Label(
        bar,
        text=L("bar_hotkeys"),
        font=FONT_SMALL,
        bg=HDR_BG,
        fg=MUTED,
    )
    bar_hotkeys_lbl.pack(side="right")

    # 4. Main Two-Column Body
    body = tk.Frame(root, bg=BG, padx=14, pady=8)
    body.pack(fill="both", expand=True)
    body.columnconfigure(0, weight=13)
    body.columnconfigure(1, weight=7)
    body.rowconfigure(0, weight=1)

    left = tk.Frame(body, bg=BG)
    left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
    right = tk.Frame(body, bg=BG)
    right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

    def _bind_auto_wrap(container: tk.Widget, label: tk.Label, pad: int = 28) -> None:
        def _on_cfg(ev) -> None:
            if ev.widget is not container:
                return
            w = max(240, int(ev.width) - pad)
            if abs(int(label.cget("wraplength") or 0) - w) > 8:
                label.configure(wraplength=w)
        container.bind("<Configure>", _on_cfg, add="+")

    def _get_active_char_mod_display_name() -> str | None:
        cur_spec = active_char_mod_state["id"]
        if not cur_spec:
            return None
        resolved = resolve_char_mod_path(cur_spec)
        if resolved is None:
            return None
        try:
            with zipfile.ZipFile(resolved, "r") as zf:
                if "character.json" in zf.namelist():
                    d = json.loads(zf.read("character.json").decode("utf-8"))
                    nm = str(d.get("profile", {}).get("name") or "").strip()
                    if nm:
                        return nm
        except Exception:
            pass
        return resolved.stem

    def _build_char_map(lang_code: str) -> dict[str, str]:
        out: dict[str, str] = {tr(lang_code, "random_char"): "random"}
        dis = set(disabled_char_mods_state)
        for m in scan_char_mods_launcher():
            if m["id"] in dis:
                continue
            if m.get("project_kind") == "vanilla_mod":
                tag = "技能Mod" if lang_code == "zh" else "Skill Mod"
                out[f"⚡ {m['name']} [{tag}]"] = f"mod:{m['id']}"
            else:
                out[f"★ {m['name']} [Mod]"] = f"mod:{m['id']}"
        for cid in CHAR_IDS:
            out[get_char_name(cid, lang_code)] = str(cid)
        return out

    def _build_stage_map(lang_code: str) -> dict[str, str]:
        out: dict[str, str] = {}
        van_list = get_stage_list(lang_code)
        if van_list:
            out[van_list[0][1]] = "random"
        dis_sm = set(disabled_stage_mods_state)
        for sm in scan_stage_mods_launcher():
            if sm["id"] in dis_sm:
                continue
            snm = sm["name_en"] if lang_code == "en" else sm["name"]
            stag = "Stage Mod" if lang_code == "en" else "地图Mod"
            out[f"🏯 ★ {snm} [{stag}]"] = f"stage_mod:{sm['id']}"
        for sid, name in van_list[1:]:
            out[name] = str(sid)
        return out

    def _build_brain_map(lang_code: str) -> tuple[dict[str, str], dict[str, str]]:
        l2k: dict[str, str] = {}
        k2l: dict[str, str] = {}
        for bk, zh_l, en_l, _, _ in BRAIN_CATALOG:
            lb = en_l if lang_code == "en" else zh_l
            l2k[lb] = bk
            k2l[bk] = lb
        return l2k, k2l

    def _build_dev_map(lang_code: str) -> tuple[dict[str, str], dict[str, str]]:
        l2k: dict[str, str] = {}
        k2l: dict[str, str] = {}
        for dk in DEVICE_KEYS:
            lb = device_label(dk, lang_code, live_pads_state)
            l2k[lb] = dk
            k2l[dk] = lb
        return l2k, k2l

    def _build_short_style_map(lang_code: str) -> tuple[dict[str, int], dict[int, str]]:
        if lang_code == "en":
            items = [(-1, "🎲 Random Persona"), (0, "👑 All-Rounder"), (1, "🛡 Anti-Boss"), (2, "⚡ Guard-Breaker"), (3, "🌀 Wildcard")]
        else:
            items = [(-1, "🎲 随机分身"), (0, "👑 全能纳什"), (1, "🛡 破Boss反压"), (2, "⚡ 破防进攻"), (3, "🌀 乱战奇袭")]
        return {lb: sid for sid, lb in items}, {sid: lb for sid, lb in items}

    char_label_to_id: dict[str, str] = _build_char_map(init_lang)
    stage_label_to_id: dict[str, str] = _build_stage_map(init_lang)
    brain_label_to_key, brain_key_to_label = _build_brain_map(init_lang)
    dev_label_to_key, dev_key_to_label = _build_dev_map(init_lang)
    style_label_to_id, style_id_to_label = _build_short_style_map(init_lang)

    init_mode = init_mode_raw if init_mode_raw in ("1v1", "2v2", "1v3", "ffa") else "1v1"
    mode_var = tk.StringVar(value=init_mode)
    single_lane_var = tk.BooleanVar(value=bool(settings.get("single_lane", False)))
    _saved_stage_spec = str(settings.get("stage") or "random").strip()
    _init_stage_id_to_lbl = {sid: lbl for lbl, sid in stage_label_to_id.items()}
    stage_var = tk.StringVar(value=_init_stage_id_to_lbl.get(_saved_stage_spec, list(stage_label_to_id.keys())[0]))
    key_scheme_var = tk.StringVar(value="custom")

    # --- Left Card 1: Unified Flexible Match Mode & Per-Seat Roster Matrix ---
    card_roster = tk.Frame(left, bg=CARD, padx=12, pady=10, highlightbackground=BORDER, highlightthickness=1)
    card_roster.pack(fill="x", pady=(0, 8))

    r_mode_hdr = tk.Frame(card_roster, bg=CARD)
    r_mode_hdr.pack(fill="x", pady=(0, 6))
    lbl_card1 = tk.Label(
        r_mode_hdr,
        text=("1. Match Mode & Flexible Seat Roster" if init_lang == "en" else "一、玩法模式与灵活席位编排（最多 4 人同屏）"),
        font=FONT_H2,
        bg=CARD,
        fg=ACCENT_HI,
    )
    lbl_card1.pack(side="left")

    # Mode Segmented Pill Bar: [1v1] [2v2] [1v3] [4人混战]
    mode_bar = tk.Frame(card_roster, bg=CARD)
    mode_bar.pack(fill="x", pady=(0, 6))
    mode_pill_btns: dict[str, tk.Button] = {}
    for mk, zt, et in MATCH_MODES:
        b = tk.Button(
            mode_bar,
            text=(et if init_lang == "en" else zt),
            font=FONT_BOLD,
            bg=CARD2,
            fg=MUTED,
            activebackground=ACCENT,
            activeforeground="white",
            relief="flat",
            padx=14,
            pady=5,
            cursor="hand2",
            command=lambda m=mk: mode_var.set(m),
        )
        b.pack(side="left", fill="x", expand=True, padx=(0 if mk == "1v1" else 6, 0))
        mode_pill_btns[mk] = b

    # 1-Click Quick Scenario Bar (context-sensitive per mode!)
    quick_row = tk.Frame(card_roster, bg=CARD)
    quick_row.pack(fill="x", pady=(0, 8))
    lbl_quick = tk.Label(
        quick_row,
        text=("Quick:" if init_lang == "en" else "快捷组合:"),
        font=FONT_SMALL,
        bg=CARD,
        fg=MUTED,
    )
    lbl_quick.pack(side="left", padx=(0, 6))
    quick_chips_holder = tk.Frame(quick_row, bg=CARD)
    quick_chips_holder.pack(side="left", fill="x", expand=True)

    # Dynamic Seat Table Header + Rows Container (2 rows for 1v1, 4 rows for 2v2 / 1v3 / ffa)
    roster_hdr = tk.Frame(card_roster, bg=CARD2, padx=8, pady=4)
    roster_hdr.pack(fill="x")
    roster_hdr.columnconfigure(0, minsize=78)
    roster_hdr.columnconfigure(1, weight=3)
    roster_hdr.columnconfigure(2, weight=4)
    roster_hdr.columnconfigure(3, weight=3)
    lbl_col_seat = tk.Label(roster_hdr, text=("Seat" if init_lang == "en" else "席位 / 阵营"), font=FONT_SMALL, bg=CARD2, fg=MUTED, anchor="w")
    lbl_col_seat.grid(row=0, column=0, sticky="w")
    lbl_col_char = tk.Label(roster_hdr, text=("Fighter" if init_lang == "en" else "参战角色"), font=FONT_SMALL, bg=CARD2, fg=MUTED, anchor="w", padx=4)
    lbl_col_char.grid(row=0, column=1, sticky="w")
    lbl_col_brain = tk.Label(roster_hdr, text=("Player / AI Engine" if init_lang == "en" else "控制方 / AI 版本"), font=FONT_SMALL, bg=CARD2, fg=MUTED, anchor="w", padx=4)
    lbl_col_brain.grid(row=0, column=2, sticky="w")
    lbl_col_ctx = tk.Label(roster_hdr, text=("Controller / Info" if init_lang == "en" else "控制器 / 说明"), font=FONT_SMALL, bg=CARD2, fg=MUTED, anchor="w", padx=4)
    lbl_col_ctx.grid(row=0, column=3, sticky="w")

    seats_table_frame = tk.Frame(card_roster, bg=CARD, pady=2)
    seats_table_frame.pack(fill="x")
    seat_row_widgets: dict[int, dict[str, Any]] = {}

    # Stage + 1v1 Single-Lane Footer inside Card 1
    r_stage = tk.Frame(card_roster, bg=CARD)
    r_stage.pack(fill="x", pady=(6, 0))
    lbl_stage = tk.Label(r_stage, text=L("lbl_stage"), font=FONT_BODY, bg=CARD, fg=FG, width=10, anchor="w")
    lbl_stage.pack(side="left")
    cb_stage = ttk.Combobox(r_stage, textvariable=stage_var, values=list(stage_label_to_id.keys()), state="readonly", width=24, font=FONT_SMALL, style="Dark.TCombobox")
    cb_stage.pack(side="left", fill="x", expand=True)
    cb_stage.bind("<<ComboboxSelected>>", lambda e: (e.widget.selection_clear(), _maybe_persist()))

    chk_single_lane = tk.Checkbutton(
        r_stage,
        text=("Single Lane" if init_lang == "en" else "单线模式 (1v1 V3.0)"),
        variable=single_lane_var,
        font=FONT_SMALL,
        bg=CARD,
        fg=ACCENT_HI,
        selectcolor=CARD2,
        activebackground=CARD,
        activeforeground=ACCENT_HI,
        cursor="hand2",
    )

    # --- Left Card 2: Multi-Controller Hub, Graphics & Mods (Mods Hub 100% Untouched!) ---
    card_opt = tk.Frame(left, bg=CARD, padx=12, pady=9, highlightbackground=BORDER, highlightthickness=1)
    card_opt.pack(fill="x")
    lbl_card3 = tk.Label(
        card_opt,
        text=("2. Controllers, Graphics & Mods" if init_lang == "en" else "二、多人控制器、画面渲染与 Mods"),
        font=FONT_H2,
        bg=CARD,
        fg=ACCENT_HI,
    )
    lbl_card3.pack(anchor="w", pady=(0, 5))

    r_ctrl = tk.Frame(card_opt, bg=CARD)
    r_ctrl.pack(fill="x", pady=(0, 3))
    lbl_ctrl_row = tk.Label(r_ctrl, text=("Controls:" if init_lang == "en" else "控制器:"), font=FONT_BODY, bg=CARD, fg=FG, width=10, anchor="w")
    lbl_ctrl_row.pack(side="left")
    btn_ctrl_hub = tk.Button(
        r_ctrl,
        text=("🎮 Controller Pairing & Keybinds" if init_lang == "en" else "🎮 多人控制器配对与改键中心"),
        font=FONT_BOLD,
        bg="#1e3a5f",
        fg=GOLD,
        activebackground=ACCENT,
        activeforeground="white",
        relief="flat",
        padx=12,
        pady=4,
        cursor="hand2",
    )
    btn_ctrl_hub.pack(side="left", padx=(0, 8))
    ctrl_status_var = tk.StringVar(value="")
    lbl_ctrl_status = tk.Label(r_ctrl, textvariable=ctrl_status_var, font=FONT_SMALL, bg=CARD, fg=MUTED, anchor="w")
    lbl_ctrl_status.pack(side="left", fill="x", expand=True)

    zoom_var = tk.IntVar(value=int(settings.get("zoom", 3)))
    sound_var = tk.BooleanVar(value=bool(settings.get("sound_on", True)))
    hd_var = tk.BooleanVar(value=bool(settings.get("hd_renderer", _has_hd_client())))
    compat_manual_var = tk.BooleanVar(value=bool(settings.get("compat_manual", False)))
    debug_hitboxes_var = tk.BooleanVar(value=bool(settings.get("debug_hitboxes", False)))
    record_replay_var = tk.BooleanVar(value=bool(settings.get("record_replay", True)))

    # --- Display / Graphics Options (strictly visual settings) ---
    tk.Frame(card_opt, bg=BORDER, height=1).pack(fill="x", pady=(5, 4))

    r3 = tk.Frame(card_opt, bg=CARD)
    r3.pack(fill="x", pady=1)
    lbl_zoom = tk.Label(r3, text=L("lbl_zoom"), font=FONT_BODY, bg=CARD, fg=FG, width=10, anchor="w")
    lbl_zoom.pack(side="left")
    for z in (2, 3, 4):
        tk.Radiobutton(
            r3,
            text=f"{z}x",
            variable=zoom_var,
            value=z,
            font=FONT_SMALL,
            bg=CARD,
            fg=FG,
            selectcolor=CARD2,
            activebackground=CARD,
            activeforeground=FG,
            cursor="hand2",
        ).pack(side="left", padx=(0, 8))

    r4 = tk.Frame(card_opt, bg=CARD)
    r4.pack(fill="x", pady=(2, 2))
    lbl_render = tk.Label(r4, text=L("lbl_render"), font=FONT_BODY, bg=CARD, fg=GOLD, width=10, anchor="w")
    lbl_render.pack(side="left")
    chk_hd = tk.Checkbutton(
        r4,
        text=L("chk_hd"),
        variable=hd_var,
        font=FONT_BOLD,
        bg=CARD,
        fg=GREEN if _has_hd_client() else MUTED,
        selectcolor=CARD2,
        activebackground=CARD,
        activeforeground=GREEN,
        cursor="hand2",
        state="normal" if _has_hd_client() else "disabled",
    )
    chk_hd.pack(side="left")

    r4_mods = tk.Frame(card_opt, bg=CARD)
    r4_mods.pack(fill="x", pady=(3, 2))
    lbl_mods_hub = tk.Label(r4_mods, text=L("lbl_mods_hub"), font=FONT_BODY, bg=CARD, fg=FG, width=10, anchor="w")
    lbl_mods_hub.pack(side="left")
    btn_mods_hub = tk.Button(
        r4_mods,
        text=L("btn_mods_hub"),
        font=FONT_BOLD,
        bg="#263159",
        fg="#c7d2fe",
        activebackground="#4f46e5",
        activeforeground="white",
        relief="flat",
        padx=12,
        pady=4,
        cursor="hand2",
    )
    btn_mods_hub.pack(side="left", padx=(0, 8))
    mods_summary_var = tk.StringVar(value=L("mods_sum_vanilla"))
    lbl_mods_summary = tk.Label(
        r4_mods,
        textvariable=mods_summary_var,
        font=FONT_SMALL,
        bg=CARD,
        fg=MUTED,
        anchor="w",
    )
    lbl_mods_summary.pack(side="left", fill="x", expand=True)

    # --- General Switches (Manual Entry hidden inside Advanced dialog to prevent newcomer confusion!) ---
    tk.Frame(card_opt, bg=BORDER, height=1).pack(fill="x", pady=(5, 4))

    r5 = tk.Frame(card_opt, bg=CARD)
    r5.pack(fill="x", pady=1)
    lbl_misc = tk.Label(r5, text=L("lbl_misc"), font=FONT_BODY, bg=CARD, fg=FG, width=10, anchor="w")
    lbl_misc.pack(side="left")
    chk_sound = tk.Checkbutton(
        r5,
        text=L("chk_sound"),
        variable=sound_var,
        font=FONT_SMALL,
        bg=CARD,
        fg=FG,
        selectcolor=CARD2,
        activebackground=CARD,
        activeforeground=FG,
        cursor="hand2",
    )
    chk_sound.pack(side="left", padx=(0, 12))
    chk_replay = tk.Checkbutton(
        r5,
        text=L("chk_replay"),
        variable=record_replay_var,
        font=FONT_SMALL,
        bg=CARD,
        fg=ACCENT_HI,
        selectcolor=CARD2,
        activebackground=CARD,
        activeforeground=ACCENT_HI,
        cursor="hand2",
    )
    chk_replay.pack(side="left")

    btn_advanced = tk.Button(
        r5,
        text=L("btn_advanced"),
        font=FONT_SMALL,
        bg=CARD2,
        fg=MUTED,
        activebackground=ACCENT,
        activeforeground="white",
        relief="flat",
        padx=8,
        pady=2,
        cursor="hand2",
    )
    btn_advanced.pack(side="right")

    btn_manual_warn = tk.Button(
        r5,
        text=L("pill_manual_on"),
        font=FONT_SMALL,
        bg="#3b2a0b",
        fg=GOLD,
        activebackground="#523b10",
        activeforeground=GOLD,
        relief="flat",
        padx=8,
        pady=2,
        cursor="hand2",
    )

    btn_hitbox_badge = tk.Button(
        r5,
        text=L("pill_hitbox_on"),
        font=FONT_SMALL,
        bg="#11382a",
        fg=GREEN,
        activebackground="#1a523e",
        activeforeground=GREEN,
        relief="flat",
        padx=8,
        pady=2,
        cursor="hand2",
    )

    def refresh_manual_badge(*_: Any) -> None:
        if compat_manual_var.get():
            btn_manual_warn.pack(side="right", padx=(0, 6))
        else:
            btn_manual_warn.pack_forget()
        if debug_hitboxes_var.get():
            btn_hitbox_badge.pack(side="right", padx=(0, 6))
        else:
            btn_hitbox_badge.pack_forget()

    # --- Right Card 1: Current Match Lineup, Beginner Quick-Tips & Full Guide Button ---
    card_takeover = tk.Frame(right, bg=CARD, padx=12, pady=9, highlightbackground=BORDER, highlightthickness=1)
    card_takeover.pack(fill="x", pady=(0, 8))
    right1_hdr = tk.Frame(card_takeover, bg=CARD)
    right1_hdr.pack(fill="x", pady=(0, 5))
    lbl_right1 = tk.Label(right1_hdr, text=L("right1_title"), font=FONT_H2, bg=CARD, fg=GREEN)
    lbl_right1.pack(side="left")
    btn_open_guide = tk.Button(
        right1_hdr,
        text=L("btn_help_card"),
        font=FONT_SMALL,
        bg="#1b3152",
        fg=GOLD,
        activebackground=ACCENT,
        activeforeground="white",
        relief="flat",
        padx=9,
        pady=2,
        cursor="hand2",
    )
    btn_open_guide.pack(side="right")

    takeover_txt = tk.Text(
        card_takeover,
        font=FONT_SMALL,
        bg=CARD2,
        fg=FG,
        relief="flat",
        borderwidth=0,
        highlightthickness=0,
        wrap="word" if init_lang == "en" else "char",
        width=48,
        height=11,
        padx=10,
        pady=8,
        cursor="arrow",
        state="disabled",
    )
    takeover_txt.pack(fill="x")

    # --- Right Card 2: Active Keybind Cheat Sheet + Friendly Status ---
    card_keys = tk.Frame(right, bg=CARD, padx=12, pady=9, highlightbackground=BORDER, highlightthickness=1)
    card_keys.pack(fill="both", expand=True)
    lbl_right2 = tk.Label(card_keys, text=L("right2_title"), font=FONT_H2, bg=CARD, fg=GOLD)
    lbl_right2.pack(anchor="w", pady=(0, 4))

    keymap_lbl = tk.Label(card_keys, text="", font=FONT_MONO, bg=CARD2, fg=FG, justify="left", anchor="nw", padx=10, pady=7)
    keymap_lbl.pack(fill="x")

    status_var = tk.StringVar(value=L("status_ready_no_rom"))
    lbl_status = tk.Label(card_keys, textvariable=status_var, font=FONT_BOLD, bg=CARD, fg=ACCENT_HI, wraplength=560, justify="left", anchor="w")
    lbl_status.pack(fill="x", pady=(8, 2))
    _bind_auto_wrap(card_keys, lbl_status, pad=26)

    tip_lbl = tk.Label(
        card_keys,
        text=L("tip_bottom"),
        font=FONT_SMALL,
        bg=CARD,
        fg=MUTED,
        wraplength=560,
        justify="left",
        anchor="w",
    )
    tip_lbl.pack(fill="x")
    _bind_auto_wrap(card_keys, tip_lbl, pad=26)

    # --- Helper Functions ---
    def get_active_kb_map() -> dict[str, str]:
        sc = key_scheme_var.get()
        if sc == "arrows":
            return dict(KB_PRESET_ARROWS)
        if sc == "custom":
            return {**KB_PRESET_WASD, **custom_kb_state}
        return dict(KB_PRESET_WASD)

    def refresh_rom_banner() -> None:
        info = rom_state.get("info")
        cur_lang = lang_var.get()
        if not info:
            rom_bar.configure(bg=RED_BG, highlightbackground=RED_BD)
            rom_dot_lbl.configure(bg=RED_BG, fg=RED)
            rom_text_lbl.configure(bg=RED_BG, fg="#fecaca")
            rom_text_var.set(L("rom_missing"))
            if session_holder["cur"] is None:
                btn_start.configure(state="disabled", bg="#263248")
            return

        tier = info.get("tier", "yellow")
        fname = info.get("name", "")
        label = get_rom_label(info, cur_lang)
        if tier == "green":
            rom_bar.configure(bg=GREEN_BG, highlightbackground=GREEN_BD)
            rom_dot_lbl.configure(bg=GREEN_BG, fg=GREEN)
            rom_text_lbl.configure(bg=GREEN_BG, fg="#bbf7d0")
            rom_text_var.set(L("rom_loaded", label=label, fname=fname))
        else:
            rom_bar.configure(bg=YELLOW_BG, highlightbackground=YELLOW_BD)
            rom_dot_lbl.configure(bg=YELLOW_BG, fg=GOLD)
            rom_text_lbl.configure(bg=YELLOW_BG, fg="#fde68a")
            rom_text_var.set(L("rom_loaded", label=label, fname=fname))

        if session_holder["cur"] is None:
            btn_start.configure(state="normal", bg=ACCENT)

    def pick_rom_file() -> None:
        cur_lang = lang_var.get()
        init_dir = str(ROMS_DIR if ROMS_DIR.exists() else ROOT)
        fp = filedialog.askopenfilename(
            title=L("dlg_rom_title"),
            initialdir=init_dir,
            filetypes=[
                (L("dlg_rom_ft1"), "*.md *.bin *.gen *.smd *.zip"),
                (L("dlg_rom_ft2"), "*.*"),
            ],
        )
        if not fp:
            return
        try:
            info = import_rom_file(Path(fp), persist_copy=True, lang=cur_lang)
            rom_state["info"] = info
            persist_current_settings()
            refresh_rom_banner()
            if info["tier"] == "green":
                set_idle_status("status_rom_green", GREEN, label=get_rom_label(info, cur_lang))
            else:
                set_idle_status("status_rom_yellow", GOLD)
        except Exception as exc:
            messagebox.showerror(L("err_rom_title"), L("err_rom_msg", exc=exc))

    btn_pick_rom.configure(command=pick_rom_file)

    def refresh_takeover_guide(*_) -> None:
        cur_lang = lang_var.get()
        is_en = (cur_lang == "en")
        m = mode_var.get()
        cur_seats = roster_by_mode.get(m, default_seats_for_mode(m))
        active_slots = MODE_ACTIVE_SLOTS.get(m, (0, 3))
        resolved_devs, warns = resolve_seat_devices(m, cur_seats, live_pads_state)
        id_to_char_lbl = {cid: lbl for lbl, cid in char_label_to_id.items()}
        tmeta = TEAM_META.get(m, TEAM_META["1v1"])

        lines: list[str] = []
        if compat_manual_var.get():
            lines.append(
                "⚠ Manual Entry is ON (via ⚙ Advanced): boots from 1994 Title Screen; roster dropdowns below are bypassed."
                if is_en else
                "⚠ 当前已开启【手动进局】（在「⚙ 高级」中可关闭）：将从 1994 原版标题画面进入，上方选人与场地暂不生效。"
            )
            lines.append("")
        for s in active_slots:
            sc = cur_seats.get(s) or SeatConfig(s)
            zh_b, en_b, _ = tmeta.get(s, (f"{s + 1}P", f"{s + 1}P", ACCENT_HI))
            seat_tag = en_b if is_en else zh_b
            ch_lbl = id_to_char_lbl.get(sc.char_id, L("random_char"))
            if sc.brain_kind == "human":
                eff_dev = resolved_devs.get(s, sc.device)
                role_s = f"{'Human' if is_en else '人类'} · {device_label(eff_dev, cur_lang, live_pads_state)}"
            elif sc.brain_kind == "ai":
                role_s = brain_label(sc.brain, cur_lang)
            else:
                role_s = brain_label(sc.brain, cur_lang)
            lines.append(f"• [{seat_tag}] {ch_lbl}  →  {role_s}")

        if warns:
            lines.append("")
            lines.append(
                "⚠ Duplicate controller assigned — open Controller Hub to assign separate devices!"
                if is_en else "⚠ 检测到有玩家分配了重复控制器，请点左侧「多人控制器配对与改键中心」分开绑定！"
            )
        lines.append("")
        if is_en:
            lines.append("• Quick Hotkeys: F1 HD/CRT/Raw · Alt+Enter Fullscreen · F5 Rematch · F9 Random · F11 Toggle AI · F12 Shot.")
            lines.append("• Need help with AI versions, 2–4P multi-pad setup, Mods, or replays? Click [📖 Full Guide →] above!")
        else:
            lines.append("• 局内热键：F1 切高清/CRT/原版 · Alt+Enter 全屏 · F5 重开 · F9 随机换将 · F11 暂停/接管 AI · F12 截图。")
            lines.append("• 新手推荐：想了解各版本 AI 区别、2~4人多手柄配对、Mods 或录像回放，请点右上角【📖 完整新手手册 →】！")

        takeover_txt.configure(state="normal")
        takeover_txt.delete("1.0", "end")
        takeover_txt.insert("1.0", "\n".join(lines))
        takeover_txt.configure(state="disabled")

    def refresh_keymap(*_) -> None:
        cur_lang = lang_var.get()
        is_en = (cur_lang == "en")
        m = mode_var.get()
        cur_seats = roster_by_mode.get(m, default_seats_for_mode(m))
        resolved_devs, _ = resolve_seat_devices(m, cur_seats, live_pads_state)
        kb1 = {**KB_PRESET_WASD, **custom_kb_state}
        kb2 = {**KB2_PRESET_NUMPAD, **custom_kb2_state}
        f1 = lambda k: format_kb_token(kb1.get(k, ""))
        f2 = lambda k: format_kb_token(kb2.get(k, ""))

        pa = format_pad_tokens(custom_pad_state.get("A", []), lang=cur_lang)
        pb = format_pad_tokens(custom_pad_state.get("B", []), lang=cur_lang)
        pc = format_pad_tokens(custom_pad_state.get("C", []), lang=cur_lang)
        px = format_pad_tokens(custom_pad_state.get("X", []), lang=cur_lang)
        py = format_pad_tokens(custom_pad_state.get("Y", []), lang=cur_lang)
        pz = format_pad_tokens(custom_pad_state.get("Z", []), lang=cur_lang)

        lines: list[str] = []
        if is_en:
            lines.append(f"⌨ KB1 Move: {f1('Up')}/{f1('Down')}/{f1('Left')}/{f1('Right')}  Start: {f1('Start')}")
            lines.append(f"   A/B/C: {f1('A')} / {f1('B')} / {f1('C')}   X/Y/Z: {f1('X')} / {f1('Y')} / {f1('Z')}")
            if "kb2" in resolved_devs.values():
                lines.append(f"⌨ KB2 Move: {f2('Up')}/{f2('Down')}/{f2('Left')}/{f2('Right')}  Start: {f2('Start')}")
                lines.append(f"   A/B/C: {f2('A')} / {f2('B')} / {f2('C')}   X/Y/Z: {f2('X')} / {f2('Y')} / {f2('Z')}")
            lines.append(f"🎮 Pad A/B/C: {pa} / {pb} / {pc}")
            lines.append(f"   X/Y/Z: {px} / {py} / {pz}")
        else:
            lines.append(f"⌨ 键盘1 移动：{f1('Up')} {f1('Down')} {f1('Left')} {f1('Right')}   暂停：{f1('Start')}")
            lines.append(f"   轻/重/灵：{f1('A')} / {f1('B')} / {f1('C')}   防/换/冲：{f1('X')} / {f1('Y')} / {f1('Z')}")
            if "kb2" in resolved_devs.values():
                lines.append(f"⌨ 键盘2 移动：{f2('Up')} {f2('Down')} {f2('Left')} {f2('Right')}   暂停：{f2('Start')}")
                lines.append(f"   轻/重/灵：{f2('A')} / {f2('B')} / {f2('C')}   防/换/冲：{f2('X')} / {f2('Y')} / {f2('Z')}")
            lines.append(f"🎮 手柄 轻/重/灵：{pa} / {pb} / {pc}")
            lines.append(f"   防/换/冲：{px} / {py} / {pz}")

        conn_cnt = sum(1 for i in range(4) if live_pads_state.get(i, {}).get("connected"))
        if conn_cnt > 0:
            ctrl_status_var.set(
                f"● {conn_cnt} Gamepad(s) connected" if is_en else f"● 已实时检测到 {conn_cnt} 个手柄（点左侧配对/改键）"
            )
            lbl_ctrl_status.configure(fg=GREEN)
        else:
            ctrl_status_var.set(
                "⌨ Dual-KB ready · Plug gamepads anytime" if is_en else "⌨ 支持双人同键盘 · 插上手柄自动识别"
            )
            lbl_ctrl_status.configure(fg=MUTED)
        keymap_lbl.configure(text="\n".join(lines))

    def open_kb_dialog() -> None:
        cur_lang = lang_var.get()
        dlg = tk.Toplevel(root)
        dlg.title(L("kb_title"))
        dlg.after(10, lambda d=dlg: _apply_win32_icon(d))
        dlg.configure(bg=BG)
        dlg.transient(root)
        dlg.grab_set()
        dlg.resizable(False, False)

        working_kb = get_active_kb_map()
        listening: dict[str, str | None] = {"key": None}
        btn_widgets: dict[str, tk.Button] = {}

        tk.Label(dlg, text=L("kb_hdr"), font=FONT_H2, bg=BG, fg=ACCENT_HI).pack(anchor="w", padx=16, pady=(12, 2))
        hint_var = tk.StringVar(value=L("kb_hint"))
        hint_lbl = tk.Label(dlg, textvariable=hint_var, font=FONT_SMALL, bg=BG, fg=MUTED, wraplength=560, justify="left")
        hint_lbl.pack(anchor="w", padx=16, pady=(0, 8))

        grid_f = tk.Frame(dlg, bg=CARD, padx=14, pady=10, highlightbackground=BORDER, highlightthickness=1)
        grid_f.pack(fill="both", expand=True, padx=16)

        def refresh_btns() -> None:
            for k, b in btn_widgets.items():
                if listening["key"] == k:
                    b.configure(text=L("kb_wait_btn"), bg="#78350f", fg="#fde68a")
                else:
                    b.configure(text=format_kb_token(working_kb.get(k, "")), bg=CARD2, fg=FG)

        def start_listen(act_key: str, act_label: str) -> None:
            listening["key"] = act_key
            hint_var.set(L("kb_wait_hint", label=act_label))
            hint_lbl.configure(fg=GOLD)
            refresh_btns()

        act_lbl_w = 20 if cur_lang == "en" else 16
        for idx, (short_k, _biz_k, cn_label) in enumerate(KB_ACTIONS):
            r_i = idx // 2
            c_i = (idx % 2) * 2
            disp_lbl = get_kb_action_label(short_k, cn_label, cur_lang)
            tk.Label(grid_f, text=disp_lbl, font=FONT_SMALL, bg=CARD, fg=FG, width=act_lbl_w, anchor="w").grid(row=r_i, column=c_i, sticky="w", padx=(0, 6), pady=4)
            b = tk.Button(
                grid_f,
                text=format_kb_token(working_kb.get(short_k, "")),
                font=FONT_MONO,
                bg=CARD2,
                fg=FG,
                activebackground=ACCENT,
                activeforeground="white",
                relief="flat",
                width=12,
                pady=3,
                cursor="hand2",
                command=lambda k=short_k, lb=disp_lbl: start_listen(k, lb),
            )
            b.grid(row=r_i, column=c_i + 1, sticky="ew", padx=(0, 14 if c_i == 0 else 0), pady=4)
            btn_widgets[short_k] = b

        def on_key_press(event) -> None:
            cur = listening["key"]
            if not cur:
                return
            if event.keysym == "Escape" or getattr(event, "keycode", 0) == 0x1B:
                listening["key"] = None
                hint_var.set(L("kb_cancel_hint"))
                hint_lbl.configure(fg=MUTED)
                refresh_btns()
                return
            mapped = tk_event_to_bizhawk(event)
            if not mapped:
                hint_var.set(L("kb_unsup_hint", key=event.keysym))
                hint_lbl.configure(fg=RED)
                return
            dup = [get_kb_action_label(sk, lbl, cur_lang) for sk, _, lbl in KB_ACTIONS if sk != cur and working_kb.get(sk) == mapped]
            working_kb[cur] = mapped
            listening["key"] = None
            refresh_btns()
            nice = format_kb_token(mapped)
            if dup:
                hint_var.set(L("kb_dup_hint", nice=nice, dup=dup[0]))
                hint_lbl.configure(fg=GOLD)
            else:
                hint_var.set(L("kb_ok_hint", nice=nice, mapped=mapped))
                hint_lbl.configure(fg=GREEN)

        dlg.bind("<KeyPress>", on_key_press)

        foot = tk.Frame(dlg, bg=BG, padx=16, pady=12)
        foot.pack(fill="x")

        def load_preset_in_dlg(preset_dict: dict[str, str], title: str) -> None:
            working_kb.clear()
            working_kb.update(preset_dict)
            listening["key"] = None
            refresh_btns()
            hint_var.set(L("kb_preset_loaded", title=title))
            hint_lbl.configure(fg=ACCENT_HI)

        tk.Button(foot, text=L("kb_preset_wasd"), font=FONT_SMALL, bg="#243452", fg=FG, relief="flat", padx=10, pady=4, cursor="hand2", command=lambda: load_preset_in_dlg(KB_PRESET_WASD, L("kb_preset_wasd_name"))).pack(side="left", padx=(0, 6))
        tk.Button(foot, text=L("kb_preset_arrows"), font=FONT_SMALL, bg="#243452", fg=FG, relief="flat", padx=10, pady=4, cursor="hand2", command=lambda: load_preset_in_dlg(KB_PRESET_ARROWS, L("kb_preset_arrows_name"))).pack(side="left")

        def save_and_close() -> None:
            custom_kb_state.clear()
            custom_kb_state.update(working_kb)
            if working_kb == KB_PRESET_WASD:
                key_scheme_var.set("wasd")
            elif working_kb == KB_PRESET_ARROWS:
                key_scheme_var.set("arrows")
            else:
                key_scheme_var.set("custom")
            persist_current_settings()
            refresh_keymap()
            dlg.destroy()

        tk.Button(foot, text=L("btn_save"), font=FONT_BOLD, bg=ACCENT, fg="white", relief="flat", padx=18, pady=4, cursor="hand2", command=save_and_close).pack(side="right")
        tk.Button(foot, text=L("btn_cancel"), font=FONT_SMALL, bg="#2d3b54", fg=FG, relief="flat", padx=12, pady=4, cursor="hand2", command=dlg.destroy).pack(side="right", padx=(0, 8))

        dlg.update_idletasks()
        dw, dh = dlg.winfo_reqwidth(), dlg.winfo_reqheight()
        dx = root.winfo_x() + max(20, (root.winfo_width() - dw) // 2)
        dy = root.winfo_y() + max(20, (root.winfo_height() - dh) // 2)
        dlg.geometry(f"+{dx}+{dy}")

    def open_gamepad_dialog() -> None:
        cur_lang = lang_var.get()
        dlg = tk.Toplevel(root)
        dlg.title(L("pad_title"))
        dlg.after(10, lambda d=dlg: _apply_win32_icon(d))
        dlg.configure(bg=BG)
        dlg.transient(root)
        dlg.grab_set()
        dlg.resizable(False, False)

        poller = WindowsGamepadPoller()
        working_pad: dict[str, list[str]] = {k: list(v) for k, v in custom_pad_state.items()}
        listening: dict[str, str | None] = {"key": None}
        prev_pressed: set[str] = set()
        btn_widgets: dict[str, tk.Button] = {}
        closed_flag = {"done": False}

        tk.Label(dlg, text=L("pad_hdr"), font=FONT_H2, bg=BG, fg=GOLD).pack(anchor="w", padx=16, pady=(12, 4))

        # Live controller connection & real-time press monitor bar
        live_bar = tk.Frame(dlg, bg=CARD2, padx=12, pady=7, highlightbackground=BORDER, highlightthickness=1)
        live_bar.pack(fill="x", padx=16, pady=(0, 8))
        live_dot = tk.Label(live_bar, text="●", font=FONT_BOLD, bg=CARD2, fg=GOLD)
        live_dot.pack(side="left", padx=(0, 6))
        live_status_var = tk.StringVar(value=L("pad_detecting"))
        live_status_lbl = tk.Label(live_bar, textvariable=live_status_var, font=FONT_SMALL, bg=CARD2, fg=FG, anchor="w")
        live_status_lbl.pack(side="left", fill="x", expand=True)
        live_press_var = tk.StringVar(value=L("pad_live_none"))
        tk.Label(live_bar, textvariable=live_press_var, font=FONT_MONO, bg=CARD2, fg=ACCENT_HI).pack(side="right")

        hint_var = tk.StringVar(value=L("pad_hint"))
        hint_lbl = tk.Label(dlg, textvariable=hint_var, font=FONT_SMALL, bg=BG, fg=MUTED, wraplength=660, justify="left")
        hint_lbl.pack(anchor="w", padx=16, pady=(0, 8))

        grid_f = tk.Frame(dlg, bg=CARD, padx=14, pady=10, highlightbackground=BORDER, highlightthickness=1)
        grid_f.pack(fill="both", expand=True, padx=16)

        def refresh_btns() -> None:
            for k, b in btn_widgets.items():
                if listening["key"] == k:
                    b.configure(text=L("pad_wait_btn"), bg="#78350f", fg="#fde68a")
                else:
                    b.configure(text=format_pad_tokens(working_pad.get(k, []), lang=cur_lang), bg=CARD2, fg=FG)

        def start_listen(act_key: str, act_label: str) -> None:
            listening["key"] = act_key
            hint_var.set(L("pad_wait_hint", label=act_label))
            hint_lbl.configure(fg=GOLD)
            refresh_btns()

        act_lbl_w = 20 if cur_lang == "en" else 16
        pad_btn_w = 22 if cur_lang == "en" else 18
        for idx, (short_k, _biz_k, cn_label) in enumerate(KB_ACTIONS):
            r_i = idx // 2
            c_i = (idx % 2) * 2
            disp_lbl = get_kb_action_label(short_k, cn_label, cur_lang)
            tk.Label(grid_f, text=disp_lbl, font=FONT_SMALL, bg=CARD, fg=FG, width=act_lbl_w, anchor="w").grid(row=r_i, column=c_i, sticky="w", padx=(0, 6), pady=4)
            b = tk.Button(
                grid_f,
                text=format_pad_tokens(working_pad.get(short_k, []), lang=cur_lang),
                font=FONT_SMALL,
                bg=CARD2,
                fg=FG,
                activebackground=ACCENT,
                activeforeground="white",
                relief="flat",
                width=pad_btn_w,
                pady=3,
                cursor="hand2",
                command=lambda k=short_k, lb=disp_lbl: start_listen(k, lb),
            )
            b.grid(row=r_i, column=c_i + 1, sticky="ew", padx=(0, 14 if c_i == 0 else 0), pady=4)
            btn_widgets[short_k] = b

        def on_esc(event) -> None:
            if event.keysym == "Escape" and listening["key"]:
                listening["key"] = None
                hint_var.set(L("pad_cancel_hint"))
                hint_lbl.configure(fg=MUTED)
                refresh_btns()

        dlg.bind("<KeyPress>", on_esc)

        def poll_loop() -> None:
            if closed_flag["done"]:
                return
            nonlocal prev_pressed
            connected, dev_desc, pressed = poller.poll(lang=cur_lang)
            cur_set = set(pressed)
            newly_pressed = [t for t in pressed if t not in prev_pressed]
            prev_pressed = cur_set

            if connected:
                live_dot.configure(fg=GREEN)
                live_status_var.set(L("pad_connected", dev=dev_desc))
                live_status_lbl.configure(fg="#bbf7d0")
            else:
                live_dot.configure(fg=GOLD)
                live_status_var.set(L("pad_disconnected"))
                live_status_lbl.configure(fg="#fde68a")

            if pressed:
                live_press_var.set(L("pad_live_key", key=format_pad_tokens(pressed[:1], lang=cur_lang)))
            else:
                live_press_var.set(L("pad_live_none"))

            cur_act = listening["key"]
            if cur_act and newly_pressed:
                tok = newly_pressed[0]
                # Keep paired Dpad + LeftStick support if user binds standard direction on XInput
                if cur_act in ("Up", "Down", "Left", "Right") and tok.startswith("X1 "):
                    pair_map = {
                        "X1 DpadUp": ["X1 DpadUp", "X1 LStickUp", "J1 POV1U"],
                        "X1 LStickUp": ["X1 DpadUp", "X1 LStickUp", "J1 POV1U"],
                        "X1 DpadDown": ["X1 DpadDown", "X1 LStickDown", "J1 POV1D"],
                        "X1 LStickDown": ["X1 DpadDown", "X1 LStickDown", "J1 POV1D"],
                        "X1 DpadLeft": ["X1 DpadLeft", "X1 LStickLeft", "J1 POV1L"],
                        "X1 LStickLeft": ["X1 DpadLeft", "X1 LStickLeft", "J1 POV1L"],
                        "X1 DpadRight": ["X1 DpadRight", "X1 LStickRight", "J1 POV1R"],
                        "X1 LStickRight": ["X1 DpadRight", "X1 LStickRight", "J1 POV1R"],
                    }
                    new_toks = pair_map.get(tok, [tok])
                else:
                    # Replace matching family (X1 or J1) while preserving fallback of the other family
                    fam = "X1 " if tok.startswith("X1 ") else "J1 "
                    others = [t for t in working_pad.get(cur_act, []) if not t.startswith(fam)]
                    new_toks = [tok] + others

                dup = [
                    get_kb_action_label(sk, lbl, cur_lang) for sk, _, lbl in KB_ACTIONS
                    if sk != cur_act and tok in working_pad.get(sk, [])
                ]
                working_pad[cur_act] = new_toks
                listening["key"] = None
                refresh_btns()
                nice = format_pad_tokens([tok], lang=cur_lang)
                if dup:
                    hint_var.set(L("pad_dup_hint", nice=nice, dup=dup[0]))
                    hint_lbl.configure(fg=GOLD)
                else:
                    hint_var.set(L("pad_ok_hint", nice=nice, tok=tok))
                    hint_lbl.configure(fg=GREEN)

            dlg.after(33, poll_loop)

        foot = tk.Frame(dlg, bg=BG, padx=16, pady=12)
        foot.pack(fill="x")

        def load_pad_preset(preset_obj: dict[str, list[str]], title: str) -> None:
            for k, v in preset_obj.items():
                working_pad[k] = list(v)
            listening["key"] = None
            refresh_btns()
            hint_var.set(L("pad_preset_loaded", title=title))
            hint_lbl.configure(fg=ACCENT_HI)

        tk.Button(foot, text=L("pad_preset_std"), font=FONT_SMALL, bg="#243452", fg=FG, relief="flat", padx=10, pady=4, cursor="hand2", command=lambda: load_pad_preset(PAD_PRESET_DEFAULT, L("pad_preset_std_name"))).pack(side="left", padx=(0, 6))
        tk.Button(foot, text=L("pad_preset_trg"), font=FONT_SMALL, bg="#243452", fg=FG, relief="flat", padx=10, pady=4, cursor="hand2", command=lambda: load_pad_preset(PAD_PRESET_TRIGGERS, L("pad_preset_trg_name"))).pack(side="left")

        def close_dlg() -> None:
            closed_flag["done"] = True
            dlg.destroy()

        def save_and_close() -> None:
            custom_pad_state.clear()
            for k, v in working_pad.items():
                custom_pad_state[k] = list(v)
            persist_current_settings()
            build_play_config(
                key_scheme=key_scheme_var.get(),
                custom_kb=custom_kb_state,
                custom_pad=custom_pad_state,
                zoom=int(zoom_var.get()),
                sound_on=bool(sound_var.get()),
                preserve_user_gamepad=True,
            )
            refresh_keymap()
            close_dlg()

        tk.Button(foot, text=L("btn_save"), font=FONT_BOLD, bg=ACCENT, fg="white", relief="flat", padx=18, pady=4, cursor="hand2", command=save_and_close).pack(side="right")
        tk.Button(foot, text=L("btn_cancel"), font=FONT_SMALL, bg="#2d3b54", fg=FG, relief="flat", padx=12, pady=4, cursor="hand2", command=close_dlg).pack(side="right", padx=(0, 8))

        dlg.protocol("WM_DELETE_WINDOW", close_dlg)
        dlg.update_idletasks()
        dw, dh = dlg.winfo_reqwidth(), dlg.winfo_reqheight()
        dx = root.winfo_x() + max(20, (root.winfo_width() - dw) // 2)
        dy = root.winfo_y() + max(20, (root.winfo_height() - dh) // 2)
        dlg.geometry(f"+{dx}+{dy}")
        dlg.after(50, poll_loop)

    def stop_replay_viewer() -> None:
        rp = replay_proc_holder.get("cur")
        if rp is not None and rp.poll() is None:
            try:
                rp.terminate()
                rp.wait(timeout=2)
            except Exception:
                try:
                    rp.kill()
                except Exception:
                    pass
        replay_proc_holder["cur"] = None

    def open_replay_library_dialog() -> None:
        cur_lang = lang_var.get()
        dlg = tk.Toplevel(root)
        dlg.title(L("rep_title"))
        dlg.after(10, lambda d=dlg: _apply_win32_icon(d))
        dlg.configure(bg=BG)
        dlg.transient(root)
        dlg.grab_set()
        sc = dpi_scale
        sx = lambda px: int(round(px * sc))
        sw_d, sh_d = dlg.winfo_screenwidth(), dlg.winfo_screenheight()
        dlg.minsize(min(sx(880), max(740, sw_d - 120)), min(sx(480), max(420, sh_d - 140)))

        # Header
        top_f = tk.Frame(dlg, bg=HDR_BG, padx=16, pady=10)
        top_f.pack(fill="x", side="top")
        tk.Label(top_f, text=L("rep_hdr"), font=FONT_H2, bg=HDR_BG, fg=ACCENT_HI).pack(side="left")
        count_var = tk.StringVar(value="")
        tk.Label(top_f, textvariable=count_var, font=FONT_SMALL, bg=HDR_BG, fg=GOLD).pack(side="right")

        sub_lbl = tk.Label(
            dlg,
            text=L("rep_sub"),
            font=FONT_SMALL,
            bg=BG,
            fg=MUTED,
            anchor="w",
            justify="left",
            wraplength=sx(940),
        )
        sub_lbl.pack(fill="x", side="top", padx=16, pady=(8, 6))
        _bind_auto_wrap(dlg, sub_lbl, pad=36)

        # Footer Action Bar (packed BOTTOM before table so buttons are ALWAYS visible at any DPI/size!)
        foot = tk.Frame(dlg, bg=HDR_BG, padx=16, pady=10)
        foot.pack(fill="x", side="bottom")

        # Details + Hotkey Hint Strip (packed BOTTOM above footer)
        detail_box = tk.Frame(dlg, bg=CARD2, padx=12, pady=8, highlightbackground=BORDER, highlightthickness=1)
        detail_box.pack(fill="x", side="bottom", padx=16, pady=(0, 8))
        detail_var = tk.StringVar(value=L("rep_detail_default"))
        lbl_detail = tk.Label(detail_box, textvariable=detail_var, font=FONT_SMALL, bg=CARD2, fg=FG, anchor="w", justify="left", wraplength=sx(920))
        lbl_detail.pack(fill="x")
        lbl_hint_rep = tk.Label(
            detail_box,
            text=L("rep_hint_bar"),
            font=FONT_SMALL,
            bg=CARD2,
            fg=MUTED,
            anchor="w",
            justify="left",
            wraplength=sx(920),
        )
        lbl_hint_rep.pack(fill="x", pady=(3, 0))
        _bind_auto_wrap(detail_box, lbl_detail, pad=28)
        _bind_auto_wrap(detail_box, lbl_hint_rep, pad=28)

        # Treeview Table Container (fills remaining middle space cleanly)
        tbl_wrap = tk.Frame(dlg, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        tbl_wrap.pack(fill="both", expand=True, padx=16, pady=(0, 8))

        cols = ("star", "time", "mode", "matchup", "stage", "badge", "result", "dur", "size")
        tree = ttk.Treeview(tbl_wrap, columns=cols, show="headings", selectmode="browse", style="Dark.Treeview")
        col_specs = [
            ("star", "★", sx(38), "center", False),
            ("time", L("rep_col_time"), sx(168), "center", False),
            ("mode", L("rep_col_mode"), sx(78), "center", False),
            ("matchup", L("rep_col_matchup"), sx(250), "w", True),
            ("stage", L("rep_col_stage"), sx(162), "w", False),
            ("badge", L("rep_col_badge"), sx(68), "center", False),
            ("result", L("rep_col_result"), sx(74), "center", False),
            ("dur", L("rep_col_dur"), sx(66), "center", False),
            ("size", L("rep_col_size"), sx(80), "e", False),
        ]
        for cid, heading, w, anc, stretch in col_specs:
            tree.heading(cid, text=heading, anchor=anc)
            tree.column(cid, width=w, minwidth=sx(34), anchor=anc, stretch=stretch)

        vsb = ttk.Scrollbar(tbl_wrap, orient="vertical", command=tree.yview, style="Dark.Vertical.TScrollbar")
        tree.configure(yscrollcommand=vsb.set)
        tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        tree.tag_configure("odd", background="#162033", foreground=FG)
        tree.tag_configure("even", background="#1b273e", foreground=FG)
        tree.tag_configure("starred_odd", background="#1d2433", foreground="#fde68a")
        tree.tag_configure("starred_even", background="#232b3e", foreground="#fde68a")

        empty_lbl = tk.Label(
            tbl_wrap,
            text=L("rep_empty"),
            font=FONT_BODY,
            bg=CARD,
            fg=MUTED,
            justify="center",
        )

        row_map: dict[str, dict[str, Any]] = {}

        def fmt_dur(sec: float) -> str:
            s = max(0, int(round(sec)))
            return f"{s // 60:02d}:{s % 60:02d}"

        def get_selected_item() -> dict[str, Any] | None:
            sel = tree.selection()
            if not sel:
                return None
            return row_map.get(sel[0])

        def update_detail(*_) -> None:
            item = get_selected_item()
            if not item:
                detail_var.set(L("rep_detail_default") if row_map else L("rep_detail_empty"))
                return
            styles = []
            if item.get("p1_style"):
                styles.append(f"1P:{item['p1_style']}")
            if item.get("p2_style"):
                styles.append(f"2P:{item['p2_style']}")
            style_s = L("rep_detail_style", s=" / ".join(styles)) if styles else ""
            crc_s = item.get("rom_crc32") or L("rep_unknown")
            dec_n = item.get("decisions_count", 0)
            detail_var.set(
                L("rep_detail_row", fname=item["path"].name, frames=item["total_frames"], decs=dec_n, style=style_s, crc=crc_s)
            )

        def refresh_table(select_path: Path | None = None) -> None:
            for iid in tree.get_children():
                tree.delete(iid)
            row_map.clear()
            items = list_replays()
            star_n = sum(1 for x in items if x["starred"])
            count_var.set(L("rep_count", total=len(items), starred=star_n))
            if not items:
                empty_lbl.place(relx=0.5, rely=0.52, anchor="center")
                update_detail()
                return
            empty_lbl.place_forget()
            target_iid = None
            for idx, it in enumerate(items):
                iid = f"r_{idx}"
                mode_s, matchup_s, stage_s, res_s = format_replay_localized(it, cur_lang)
                it["matchup_disp"] = matchup_s
                row_map[iid] = it
                tag = ("starred_odd" if idx % 2 else "starred_even") if it["starred"] else ("odd" if idx % 2 else "even")
                tree.insert(
                    "",
                    "end",
                    iid=iid,
                    values=(
                        "★" if it["starred"] else "",
                        it["created_at"],
                        mode_s,
                        matchup_s,
                        stage_s,
                        it["ai_badge"],
                        res_s,
                        fmt_dur(it["duration_s"]),
                        f"{it['size_kb']:.1f} KB",
                    ),
                    tags=(tag,),
                )
                if select_path is not None and it["path"].resolve() == select_path.resolve():
                    target_iid = iid
            if target_iid:
                tree.selection_set(target_iid)
                tree.focus(target_iid)
                tree.see(target_iid)
            elif items:
                tree.selection_set("r_0")
                tree.focus("r_0")
            update_detail()

        def watch_selected(*_) -> None:
            item = get_selected_item()
            if not item:
                messagebox.showinfo(L("info_already_running_title"), L("rep_sel_prompt"), parent=dlg)
                return
            if session_holder.get("cur") is not None:
                messagebox.showwarning(L("rep_busy_title"), L("rep_busy_msg"), parent=dlg)
                return
            info = rom_state.get("info")
            if not info:
                messagebox.showwarning(L("warn_no_rom_title"), L("rep_norom_msg"), parent=dlg)
                return
            rep_crc = str(item.get("rom_crc32") or "").upper()
            cur_crc = str(info.get("crc32") or "").upper()
            is_ss_anchor = (item.get("anchor") in ("savestate", "gpgx_savestate"))
            same_replay_group = (rep_crc == cur_crc) or (
                (not is_ss_anchor)
                and any((rep_crc in grp) and (cur_crc in grp) for grp in REPLAY_COMPAT_GROUPS)
            )
            if rep_crc and cur_crc and (not same_replay_group):
                ok_go = messagebox.askyesno(
                    L("rep_crc_title"),
                    L("rep_crc_msg", rep_crc=rep_crc, cur_crc=cur_crc),
                    parent=dlg,
                )
                if not ok_go:
                    return
            try:
                stop_replay_viewer()
                proc = launch_replay_viewer(
                    item["path"],
                    rom_path=Path(info["abs_path"]),
                    rom_crc32=cur_crc,
                    zoom=int(zoom_var.get()),
                    sound_on=bool(sound_var.get()),
                    hd_renderer=bool(hd_var.get()),
                    hd_pack_dirs=resolve_enabled_hd_pack_dirs(enabled_hd_packs_state, order_ids=hd_pack_order_state),
                    debug_hitboxes=bool(debug_hitboxes_var.get()),
                )
                replay_proc_holder["cur"] = proc
                set_idle_status("rep_playing_status", GOLD, matchup=item.get("matchup_disp", item["matchup_cn"]))
            except Exception as exc:
                messagebox.showerror(L("rep_play_err_title"), L("rep_play_err_msg", exc=exc), parent=dlg)

        def star_selected() -> None:
            item = get_selected_item()
            if not item:
                return
            try:
                new_p = toggle_star_replay(item["path"])
                refresh_table(select_path=new_p)
            except Exception as exc:
                messagebox.showerror(L("rep_err_op_title"), str(exc), parent=dlg)

        def locate_selected() -> None:
            item = get_selected_item()
            if not item:
                return
            fp = item["path"].resolve()
            if not fp.exists():
                refresh_table()
                return
            try:
                if sys.platform == "win32":
                    subprocess.Popen(["explorer", f"/select,{fp}"])
                else:
                    os.startfile(str(fp.parent))
            except Exception as exc:
                messagebox.showerror(L("rep_err_dir_title"), str(exc), parent=dlg)

        def open_replays_folder() -> None:
            REPLAYS_DIR.mkdir(parents=True, exist_ok=True)
            try:
                os.startfile(str(REPLAYS_DIR.resolve()))
            except Exception as exc:
                messagebox.showerror(L("rep_err_dir_title"), str(exc), parent=dlg)

        def delete_selected() -> None:
            item = get_selected_item()
            if not item:
                return
            ok_del = messagebox.askyesno(
                L("rep_del_title"),
                L("rep_del_msg", matchup=item.get("matchup_disp", item["matchup_cn"]), ts=item["created_at"], fname=item["path"].name),
                parent=dlg,
            )
            if not ok_del:
                return
            try:
                item["path"].unlink(missing_ok=True)
                refresh_table()
            except Exception as exc:
                messagebox.showerror(L("rep_err_del_title"), str(exc), parent=dlg)

        tree.bind("<<TreeviewSelect>>", update_detail)
        tree.bind("<Double-1>", watch_selected)
        tree.bind("<Return>", watch_selected)

        # Populate Footer Action Bar
        tk.Button(foot, text=L("rep_btn_watch"), font=FONT_BOLD, bg=ACCENT, fg="white", activebackground="#1d4ed8", activeforeground="white", relief="flat", padx=18, pady=5, cursor="hand2", command=watch_selected).pack(side="left")
        tk.Button(foot, text=L("rep_btn_star"), font=FONT_SMALL, bg="#243452", fg=GOLD, activebackground=ACCENT, activeforeground="white", relief="flat", padx=12, pady=5, cursor="hand2", command=star_selected).pack(side="left", padx=(8, 0))
        tk.Button(foot, text=L("rep_btn_locate"), font=FONT_SMALL, bg="#243452", fg=FG, activebackground=ACCENT, activeforeground="white", relief="flat", padx=12, pady=5, cursor="hand2", command=locate_selected).pack(side="left", padx=(8, 0))
        tk.Button(foot, text=L("rep_btn_folder"), font=FONT_SMALL, bg="#243452", fg=FG, activebackground=ACCENT, activeforeground="white", relief="flat", padx=12, pady=5, cursor="hand2", command=open_replays_folder).pack(side="left", padx=(8, 0))
        tk.Button(foot, text=L("rep_btn_refresh"), font=FONT_SMALL, bg="#243452", fg=FG, activebackground=ACCENT, activeforeground="white", relief="flat", padx=10, pady=5, cursor="hand2", command=refresh_table).pack(side="left", padx=(8, 0))
        tk.Button(foot, text=L("rep_btn_delete"), font=FONT_SMALL, bg="#3b1d26", fg="#fca5a5", activebackground=RED, activeforeground="white", relief="flat", padx=10, pady=5, cursor="hand2", command=delete_selected).pack(side="left", padx=(8, 0))
        tk.Button(foot, text=L("rep_btn_close"), font=FONT_SMALL, bg="#2d3b54", fg=FG, relief="flat", padx=14, pady=5, cursor="hand2", command=dlg.destroy).pack(side="right")

        refresh_table()
        dw = min(sx(1060), max(780, sw_d - 80))
        dh = min(sx(560), max(460, sh_d - 100))
        dx = max(20, min(sw_d - dw - 20, root.winfo_x() + (root.winfo_width() - dw) // 2))
        dy = max(20, min(sh_d - dh - 40, root.winfo_y() + (root.winfo_height() - dh) // 2))
        dlg.geometry(f"{dw}x{dh}+{dx}+{dy}")

    def _format_pack_layers(stages_cnt: int, portraits_cnt: int, l4_cnt: int) -> str:
        parts: list[str] = []
        if stages_cnt > 0:
            parts.append(L("hdp_layer_stages", n=stages_cnt))
        if portraits_cnt > 0:
            parts.append(L("hdp_layer_portraits", n=portraits_cnt))
        if l4_cnt > 0:
            parts.append(L("hdp_layer_l4", n=l4_cnt))
        return " · ".join(parts)

    def refresh_char_roster_dropdowns(
        *,
        auto_select_mod_for_p1: bool = False,
        select_mod_id_for_p1: str | None = None,
    ) -> None:
        cur = lang_var.get()
        new_char_map = _build_char_map(cur)
        valid_ids = set(new_char_map.values())
        target_p1_mod = str(select_mod_id_for_p1 or (active_char_mod_state["id"] if auto_select_mod_for_p1 else "") or "").strip()
        if target_p1_mod and f"mod:{target_p1_mod}" in valid_ids:
            for smap in roster_by_mode.values():
                if 0 in smap:
                    smap[0].char_id = f"mod:{target_p1_mod}"
        # Gracefully reset any seat pointing to an uninstalled/removed Mod
        for smap in roster_by_mode.values():
            for sc in smap.values():
                if sc.char_id not in valid_ids:
                    sc.char_id = "random"
        char_label_to_id.clear()
        char_label_to_id.update(new_char_map)
        id_to_char_lbl = {cid: lbl for lbl, cid in new_char_map.items()}
        new_char_vals = list(new_char_map.keys())
        cur_m = mode_var.get()
        cur_seats = roster_by_mode.get(cur_m, {})
        for sl, w in seat_row_widgets.items():
            cb_c = w.get("cb_char")
            var_c = w.get("var_char")
            if cb_c is not None and var_c is not None and sl in cur_seats:
                cb_c.configure(values=new_char_vals)
                var_c.set(id_to_char_lbl.get(cur_seats[sl].char_id, new_char_vals[0]))
        refresh_takeover_guide()
        refresh_mods_summary()

    def refresh_stage_dropdown(*, select_stage_mod_id: str | None = None) -> None:
        cur = lang_var.get()
        prev_st = stage_label_to_id.get(stage_var.get(), "random")
        new_stage_map = _build_stage_map(cur)
        stage_label_to_id.clear()
        stage_label_to_id.update(new_stage_map)
        id_to_st_lbl = {sid: lbl for lbl, sid in new_stage_map.items()}
        new_vals = list(new_stage_map.keys())
        cb_stage.configure(values=new_vals)
        target = f"stage_mod:{select_stage_mod_id}" if select_stage_mod_id else prev_st
        stage_var.set(id_to_st_lbl.get(target, new_vals[0]))
        refresh_mods_summary()

    def refresh_mods_summary() -> None:
        all_packs = scan_hd_packs()
        installed_ids = {p["id"] for p in all_packs}
        enabled_hd_packs_state[:] = [pid for pid in enabled_hd_packs_state if pid in installed_ids]
        enabled_set = set(enabled_hd_packs_state)
        active_hd = [p for p in all_packs if p["id"] in enabled_set]

        cm_all = scan_char_mods_launcher()
        cm_ids = {m["id"] for m in cm_all}
        disabled_char_mods_state[:] = [x for x in disabled_char_mods_state if x in cm_ids]
        cm_cnt = sum(1 for m in cm_all if m["id"] not in disabled_char_mods_state)
        if active_char_mod_state["id"] and resolve_char_mod_path(active_char_mod_state["id"]) is None:
            active_char_mod_state["id"] = ""

        sm_all = scan_stage_mods_launcher()
        sm_ids = {m["id"] for m in sm_all}
        disabled_stage_mods_state[:] = [x for x in disabled_stage_mods_state if x in sm_ids]
        sm_cnt = sum(1 for m in sm_all if m["id"] not in disabled_stage_mods_state)

        sub_cnt = len(mod_subscriptions_state)
        if not active_hd and cm_cnt == 0 and sm_cnt == 0 and sub_cnt == 0:
            mods_summary_var.set(L("mods_sum_vanilla"))
            lbl_mods_summary.configure(fg=MUTED)
            return

        parts: list[str] = []
        if active_hd:
            st_max = min(8, sum(int(p["stages_cnt"]) for p in active_hd))
            pt_max = min(11, sum(int(p["portraits_cnt"]) for p in active_hd))
            l4_tot = sum(int(p["l4_fighters_cnt"]) for p in active_hd)
            layers = _format_pack_layers(st_max, pt_max, l4_tot)
            parts.append(L("mods_sum_hd", n=len(active_hd), layers=layers))
        else:
            parts.append(L("mods_sum_hd_proc"))

        if cm_cnt > 0:
            parts.append(L("mods_sum_char", n=cm_cnt))
        else:
            parts.append(L("mods_sum_char_van"))

        if sm_cnt > 0:
            parts.append(L("mods_sum_stage", n=sm_cnt))

        if sub_cnt > 0:
            parts.append(L("mods_sum_subs", n=sub_cnt))

        mods_summary_var.set(" · ".join(parts))
        lbl_mods_summary.configure(fg=GREEN if (active_hd or cm_cnt > 0 or sm_cnt > 0) else ACCENT_HI)

    def open_mods_hub_dialog(initial_tab: str = "hd") -> None:
        cur_lang = lang_var.get()
        ms = _get_mod_subs_mod()
        dlg = tk.Toplevel(root)
        dlg.title(L("mods_hub_title"))
        dlg.after(10, lambda d=dlg: _apply_win32_icon(d))
        dlg.configure(bg=BG)
        dlg.transient(root)
        dlg.grab_set()
        sc = dpi_scale
        sx = lambda px: int(round(px * sc))
        sw_d, sh_d = dlg.winfo_screenwidth(), dlg.winfo_screenheight()
        dlg.minsize(min(sx(820), max(680, sw_d - 100)), min(sx(520), max(440, sh_d - 120)))

        active_tab = {"key": initial_tab if initial_tab in ("hd", "char", "stage", "subs") else "hd"}
        selected_sub_filter = {"url": ""}  # "" = all subscribed sources
        dl_state = {"active": False, "cancel": False}
        fetch_state = {"active": False}

        def _safe_ui(fn: Callable[[], None]) -> None:
            try:
                if dlg.winfo_exists():
                    dlg.after(0, fn)
            except Exception:
                pass

        # ---- Top Header ----
        top_f = tk.Frame(dlg, bg=HDR_BG, padx=16, pady=10)
        top_f.pack(fill="x", side="top")
        tk.Label(top_f, text=L("mods_hub_hdr"), font=FONT_H2, bg=HDR_BG, fg=ACCENT_HI).pack(side="left")
        badge_var = tk.StringVar(value="")
        tk.Label(top_f, textvariable=badge_var, font=FONT_SMALL, bg=HDR_BG, fg=GOLD).pack(side="right")

        # ---- Segmented 4-Tab Navigation Bar ----
        tab_bar = tk.Frame(dlg, bg="#0d1424", padx=16, pady=8)
        tab_bar.pack(fill="x", side="top")
        tab_btns: dict[str, tk.Button] = {}
        tab_order = ("hd", "char", "stage", "subs")

        def _update_header_and_tabs() -> None:
            hd_all = scan_hd_packs()
            hd_ids = {p["id"] for p in hd_all}
            enabled_hd_packs_state[:] = [pid for pid in enabled_hd_packs_state if pid in hd_ids]
            cm_all = scan_char_mods_launcher()
            cm_ids = {m["id"] for m in cm_all}
            disabled_char_mods_state[:] = [x for x in disabled_char_mods_state if x in cm_ids]
            if active_char_mod_state["id"] and resolve_char_mod_path(active_char_mod_state["id"]) is None:
                active_char_mod_state["id"] = ""
            cm_on = sum(1 for m in cm_all if m["id"] not in disabled_char_mods_state)
            sm_all = scan_stage_mods_launcher()
            sm_ids = {m["id"] for m in sm_all}
            disabled_stage_mods_state[:] = [x for x in disabled_stage_mods_state if x in sm_ids]
            sm_on = sum(1 for m in sm_all if m["id"] not in disabled_stage_mods_state)
            sub_cnt = len(mod_subscriptions_state)
            badge_var.set(
                L(
                    "mods_hub_badge",
                    hd_on=len(enabled_hd_packs_state),
                    hd_tot=len(hd_all),
                    cm_on=cm_on,
                    cm_tot=len(cm_all),
                    sm_on=sm_on,
                    sm_tot=len(sm_all),
                    sub_cnt=sub_cnt,
                )
            )
            tab_btns["hd"].configure(text=L("mods_tab_hd", n=len(hd_all)))
            tab_btns["char"].configure(text=L("mods_tab_char", n=len(cm_all)))
            tab_btns["stage"].configure(text=L("mods_tab_stage", n=len(sm_all)))
            tab_btns["subs"].configure(text=L("mods_tab_subs", n=sub_cnt))
            for tk_key, btn in tab_btns.items():
                if tk_key == active_tab["key"]:
                    btn.configure(bg=ACCENT, fg="white", activebackground=ACCENT, activeforeground="white")
                else:
                    btn.configure(bg=CARD2, fg=MUTED, activebackground="#2b3d5c", activeforeground=FG)
            refresh_mods_summary()

        # ---- Tab Content Container (3 stacked frames, switched via pack/pack_forget) ----
        body_host = tk.Frame(dlg, bg=BG)
        body_host.pack(fill="both", expand=True, side="top")

        # ---- Unified Footer ----
        foot = tk.Frame(dlg, bg=HDR_BG, padx=16, pady=10)
        foot.pack(fill="x", side="bottom")

        def _make_scroll_area(parent: tk.Widget) -> tuple[tk.Canvas, tk.Frame]:
            outer = tk.Frame(parent, bg=BG, padx=16, pady=4)
            outer.pack(fill="both", expand=True)
            cvs = tk.Canvas(outer, bg=BG, highlightthickness=0, bd=0)
            sb = ttk.Scrollbar(outer, orient="vertical", command=cvs.yview, style="Dark.Vertical.TScrollbar")
            inn = tk.Frame(cvs, bg=BG)
            win_id = cvs.create_window((0, 0), window=inn, anchor="nw")
            cvs.configure(yscrollcommand=sb.set)
            cvs.pack(side="left", fill="both", expand=True)
            sb.pack(side="right", fill="y")
            inn.bind("<Configure>", lambda _e=None, c=cvs: c.configure(scrollregion=c.bbox("all")))
            cvs.bind("<Configure>", lambda ev, c=cvs, w=win_id: c.itemconfigure(w, width=ev.width))
            return cvs, inn

        CARD_OFF = "#101827"
        BORDER_ON = "#1f5e3b"
        BORDER_OFF = "#222d42"

        def _create_pill_switch(
            parent: tk.Widget,
            initial_on: bool,
            card_bg: str,
            on_click: Callable[[], None],
        ) -> tuple[tk.Canvas, Callable[[bool, str], None]]:
            sw_w = max(38, sx(42))
            sw_h = max(20, sx(22))
            pad = max(2, sx(2))
            cvs = tk.Canvas(
                parent,
                width=sw_w,
                height=sw_h,
                bg=card_bg,
                highlightthickness=0,
                bd=0,
                cursor="hand2",
            )
            st = {"on": bool(initial_on), "hover": False, "bg": card_bg}

            def _redraw() -> None:
                cvs.delete("all")
                cvs.configure(bg=st["bg"])
                is_on = st["on"]
                track_col = ("#22c55e" if st["hover"] else "#16a34a") if is_on else ("#475569" if st["hover"] else "#334155")
                r = sw_h // 2
                # Rounded pill track
                cvs.create_oval(1, 1, sw_h - 1, sw_h - 1, fill=track_col, outline=track_col)
                cvs.create_oval(sw_w - sw_h + 1, 1, sw_w - 1, sw_h - 1, fill=track_col, outline=track_col)
                cvs.create_rectangle(r, 1, sw_w - r, sw_h - 1, fill=track_col, outline=track_col)
                # Sliding circular knob
                knob_d = sw_h - pad * 2 - 2
                kx0 = (sw_w - pad - 1 - knob_d) if is_on else (pad + 1)
                ky0 = pad + 1
                knob_col = "#ffffff" if is_on else "#cbd5e1"
                cvs.create_oval(kx0, ky0, kx0 + knob_d, ky0 + knob_d, fill=knob_col, outline=knob_col)

            def _set_state(new_on: bool, new_bg: str) -> None:
                st["on"] = bool(new_on)
                st["bg"] = new_bg
                _redraw()

            cvs.bind("<Button-1>", lambda _e: on_click())
            cvs.bind("<Enter>", lambda _e: (st.__setitem__("hover", True), _redraw()))
            cvs.bind("<Leave>", lambda _e: (st.__setitem__("hover", False), _redraw()))
            _redraw()
            return cvs, _set_state

        def _set_hd_pack_enabled(pack_id: str, enable: bool) -> None:
            if enable:
                if pack_id not in enabled_hd_packs_state:
                    enabled_hd_packs_state.append(pack_id)
            else:
                enabled_hd_packs_state[:] = [x for x in enabled_hd_packs_state if x != pack_id]
            _update_header_and_tabs()
            persist_current_settings()

        def _set_char_mod_enabled(mod_id: str, enable: bool) -> None:
            if enable:
                disabled_char_mods_state[:] = [x for x in disabled_char_mods_state if x != mod_id]
            else:
                if mod_id not in disabled_char_mods_state:
                    disabled_char_mods_state.append(mod_id)
                if active_char_mod_state["id"] == mod_id:
                    active_char_mod_state["id"] = ""
            _update_header_and_tabs()
            refresh_char_roster_dropdowns(auto_select_mod_for_p1=False)
            persist_current_settings()

        def _set_stage_mod_enabled(mod_id: str, enable: bool) -> None:
            if enable:
                disabled_stage_mods_state[:] = [x for x in disabled_stage_mods_state if x != mod_id]
            else:
                if mod_id not in disabled_stage_mods_state:
                    disabled_stage_mods_state.append(mod_id)
            _update_header_and_tabs()
            refresh_stage_dropdown()
            persist_current_settings()

        # =====================================================================
        # TAB 1: HD PACKS (L3 Stages/Portraits + L4 Fighters)
        # =====================================================================
        tab_hd = tk.Frame(body_host, bg=BG)
        hd_sub_lbl = tk.Label(
            tab_hd,
            text=L("hdp_sub"),
            font=FONT_SMALL,
            bg=BG,
            fg=MUTED,
            anchor="w",
            justify="left",
            wraplength=sx(860),
        )
        hd_sub_lbl.pack(fill="x", side="top", padx=16, pady=(8, 4))
        _bind_auto_wrap(dlg, hd_sub_lbl, pad=36)
        if not _has_hd_client():
            tk.Label(
                tab_hd,
                text=L("mods_hd_disabled_hint"),
                font=FONT_SMALL,
                bg="#332712",
                fg=GOLD,
                anchor="w",
                padx=10,
                pady=4,
            ).pack(fill="x", side="top", padx=16, pady=(0, 4))

        hd_batch_bar = tk.Frame(tab_hd, bg=CARD2, highlightbackground=BORDER, highlightthickness=1, padx=12, pady=5)
        hd_batch_var = tk.StringVar(value="")
        tk.Label(hd_batch_bar, textvariable=hd_batch_var, font=FONT_SMALL, bg=CARD2, fg=ACCENT_HI, anchor="w").pack(side="left", fill="x", expand=True)
        btn_hd_dis_all = tk.Button(
            hd_batch_bar,
            text=L("mod_btn_disable_all"),
            font=FONT_SMALL,
            bg="#2a3449",
            fg="#fde68a",
            activebackground="#475569",
            activeforeground="white",
            relief="flat",
            padx=9,
            pady=1,
            cursor="hand2",
        )
        btn_hd_dis_all.pack(side="right", padx=(6, 0))
        btn_hd_en_all = tk.Button(
            hd_batch_bar,
            text=L("mod_btn_enable_all"),
            font=FONT_SMALL,
            bg="#155e37",
            fg="#bbf7d0",
            activebackground="#16a34a",
            activeforeground="white",
            relief="flat",
            padx=9,
            pady=1,
            cursor="hand2",
        )
        btn_hd_en_all.pack(side="right")

        def _launch_hd_studio() -> None:
            studio_script = ROOT / "hd_studio" / "run_hd_studio.py"
            if not studio_script.is_file():
                messagebox.showinfo(
                    "HD Studio",
                    "未找到高清工坊脚本 (hd_studio/run_hd_studio.py)。" if cur_lang != "en" else "HD Studio script not found.",
                    parent=dlg,
                )
                return
            subprocess.Popen(
                [sys.executable, str(studio_script)],
                cwd=str(ROOT),
                creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
            )

        btn_open_hd_studio = tk.Button(
            hd_batch_bar,
            text="🎨 高清工坊" if cur_lang != "en" else "🎨 HD Studio",
            font=FONT_SMALL,
            bg="#312e81",
            fg="#c7d2fe",
            activebackground="#4f46e5",
            activeforeground="white",
            relief="flat",
            padx=10,
            pady=1,
            cursor="hand2",
            command=_launch_hd_studio,
        )
        btn_open_hd_studio.pack(side="right", padx=(0, 8))

        hd_canvas, hd_inner = _make_scroll_area(tab_hd)

        def _refresh_hd_batch_bar(packs: list[dict[str, Any]]) -> None:
            if not packs:
                if hd_batch_bar.winfo_ismapped():
                    hd_batch_bar.pack_forget()
                return
            on_cnt = sum(1 for p in packs if p["id"] in enabled_hd_packs_state)
            hd_batch_var.set(L("mod_bar_hd", on=on_cnt, tot=len(packs)))
            if not hd_batch_bar.winfo_ismapped():
                hd_batch_bar.pack(fill="x", side="top", padx=16, pady=(2, 4), before=hd_canvas.master)

        def rebuild_hd_tab() -> None:
            prev_y = hd_canvas.yview()[0] if hd_inner.winfo_children() else 0.0
            for ch in hd_inner.winfo_children():
                ch.destroy()
            packs = scan_hd_packs()
            if hd_pack_order_state:
                rank_map = {pid_o: idx_o for idx_o, pid_o in enumerate(hd_pack_order_state)}
                packs.sort(key=lambda item: (rank_map.get(item["id"], 9999), -int(item.get("priority", 100)), str(item.get("id", "")).lower()))
            hd_pack_order_state[:] = [p["id"] for p in packs]
            installed_ids = {p["id"] for p in packs}
            enabled_hd_packs_state[:] = [pid for pid in enabled_hd_packs_state if pid in installed_ids]
            enabled_set = set(enabled_hd_packs_state)
            _update_header_and_tabs()
            _refresh_hd_batch_bar(packs)

            def _set_all_hd(enable: bool) -> None:
                if enable:
                    enabled_hd_packs_state[:] = [p["id"] for p in packs]
                else:
                    enabled_hd_packs_state.clear()
                persist_current_settings()
                rebuild_hd_tab()
                rebuild_subs_list_only()

            btn_hd_en_all.configure(command=lambda: _set_all_hd(True))
            btn_hd_dis_all.configure(command=lambda: _set_all_hd(False))

            if not packs:
                empty_card = tk.Frame(hd_inner, bg=CARD, highlightbackground=BORDER, highlightthickness=1, padx=20, pady=28)
                empty_card.pack(fill="x", pady=10)
                tk.Label(
                    empty_card,
                    text=L("hdp_empty"),
                    font=FONT_BODY,
                    bg=CARD,
                    fg=MUTED,
                    justify="center",
                    wraplength=sx(720),
                ).pack(fill="x")
                return

            def _add_hd_card(pk: dict[str, Any]) -> None:
                pid = pk["id"]
                pname = pk["name_en"] if cur_lang == "en" else pk["name"]
                pdesc = pk["description_en"] if cur_lang == "en" else pk["description"]
                is_on_box = {"v": pid in enabled_set}
                c_bg = CARD if is_on_box["v"] else CARD_OFF
                c_bd = BORDER_ON if is_on_box["v"] else BORDER_OFF

                card = tk.Frame(hd_inner, bg=c_bg, highlightbackground=c_bd, highlightthickness=1, padx=12, pady=8)
                card.pack(fill="x", pady=(0, 8))
                top_row = tk.Frame(card, bg=c_bg)
                top_row.pack(fill="x")

                badge_row = tk.Frame(card, bg=c_bg)
                desc_lbl_holder: list[tk.Label] = []
                meta_lbl_holder: list[tk.Label] = []

                def _apply_hd_visual() -> None:
                    on = is_on_box["v"]
                    bg_now = CARD if on else CARD_OFF
                    bd_now = BORDER_ON if on else BORDER_OFF
                    card.configure(bg=bg_now, highlightbackground=bd_now)
                    top_row.configure(bg=bg_now)
                    badge_row.configure(bg=bg_now)
                    sw_set(on, bg_now)
                    status_lbl.configure(
                        text=L("mod_status_on") if on else L("mod_status_off"),
                        bg="#133322" if on else "#1e293b",
                        fg=GREEN if on else MUTED,
                    )
                    title_lbl.configure(bg=bg_now, fg=FG if on else MUTED)
                    for ml in meta_lbl_holder:
                        ml.configure(bg=bg_now)
                    for dl in desc_lbl_holder:
                        dl.configure(bg=bg_now)

                def _do_toggle_hd() -> None:
                    is_on_box["v"] = not is_on_box["v"]
                    _set_hd_pack_enabled(pid, is_on_box["v"])
                    _apply_hd_visual()
                    _refresh_hd_batch_bar(packs)
                    if active_tab["key"] == "subs":
                        rebuild_subs_list_only()

                sw_cvs, sw_set = _create_pill_switch(top_row, is_on_box["v"], c_bg, _do_toggle_hd)
                sw_cvs.pack(side="left", padx=(0, 8))

                status_lbl = tk.Label(
                    top_row,
                    text=L("mod_status_on") if is_on_box["v"] else L("mod_status_off"),
                    font=FONT_SMALL,
                    bg="#133322" if is_on_box["v"] else "#1e293b",
                    fg=GREEN if is_on_box["v"] else MUTED,
                    padx=7,
                    pady=1,
                    cursor="hand2",
                )
                status_lbl.pack(side="left", padx=(0, 8))
                status_lbl.bind("<Button-1>", lambda _e: _do_toggle_hd())

                title_lbl = tk.Label(
                    top_row,
                    text=f"{pname}  v{pk['version']}",
                    font=FONT_BOLD,
                    bg=c_bg,
                    fg=FG if is_on_box["v"] else MUTED,
                    anchor="w",
                    cursor="hand2",
                )
                title_lbl.pack(side="left", fill="x", expand=True)
                title_lbl.bind("<Button-1>", lambda _e: _do_toggle_hd())

                def _on_remove() -> None:
                    if not messagebox.askyesno(L("hdp_rm_title"), L("hdp_rm_msg", name=pname), parent=dlg):
                        return
                    if remove_hd_pack(pid):
                        enabled_hd_packs_state[:] = [x for x in enabled_hd_packs_state if x != pid]
                        persist_current_settings()
                        rebuild_hd_tab()
                        rebuild_subs_list_only()

                def _on_move_order(delta: int) -> None:
                    if pid not in hd_pack_order_state:
                        return
                    idx_cur = hd_pack_order_state.index(pid)
                    idx_new = idx_cur + delta
                    if 0 <= idx_new < len(hd_pack_order_state):
                        hd_pack_order_state[idx_cur], hd_pack_order_state[idx_new] = (
                            hd_pack_order_state[idx_new],
                            hd_pack_order_state[idx_cur],
                        )
                        persist_current_settings()
                        rebuild_hd_tab()

                tk.Button(
                    top_row,
                    text=L("hdp_btn_remove"),
                    font=FONT_SMALL,
                    bg="#3b1d26",
                    fg="#fca5a5",
                    activebackground=RED,
                    activeforeground="white",
                    relief="flat",
                    padx=9,
                    pady=2,
                    cursor="hand2",
                    command=_on_remove,
                ).pack(side="right", padx=(6, 0))
                tk.Button(
                    top_row,
                    text="↓",
                    font=FONT_SMALL,
                    bg="#1e293b",
                    fg="#cbd5e1",
                    activebackground="#334155",
                    activeforeground="white",
                    relief="flat",
                    padx=6,
                    pady=2,
                    cursor="hand2",
                    command=lambda: _on_move_order(1),
                ).pack(side="right", padx=(3, 0))
                tk.Button(
                    top_row,
                    text="↑",
                    font=FONT_SMALL,
                    bg="#1e293b",
                    fg="#cbd5e1",
                    activebackground="#334155",
                    activeforeground="white",
                    relief="flat",
                    padx=6,
                    pady=2,
                    cursor="hand2",
                    command=lambda: _on_move_order(-1),
                ).pack(side="right", padx=(6, 0))

                badge_row.pack(fill="x", pady=(4, 0), padx=(sx(50), 0))
                if pk["stages_cnt"] > 0:
                    tk.Label(badge_row, text=L("hdp_layer_stages", n=pk["stages_cnt"]), font=FONT_SMALL, bg="#172b4d", fg=ACCENT_HI, padx=6, pady=1).pack(side="left", padx=(0, 6))
                if pk["portraits_cnt"] > 0:
                    tk.Label(badge_row, text=L("hdp_layer_portraits", n=pk["portraits_cnt"]), font=FONT_SMALL, bg="#332712", fg=GOLD, padx=6, pady=1).pack(side="left", padx=(0, 6))
                if pk["l4_fighters_cnt"] > 0:
                    tk.Label(badge_row, text=L("hdp_layer_l4", n=pk["l4_fighters_cnt"]), font=FONT_SMALL, bg="#133322", fg=GREEN, padx=6, pady=1).pack(side="left", padx=(0, 6))
                if pk.get("custom_fighters_cnt", 0) > 0:
                    cf_lbl = (
                        f"🆕 自定义角色 ×{pk['custom_fighters_cnt']}"
                        if cur_lang != "en"
                        else f"🆕 Custom Fighters ×{pk['custom_fighters_cnt']}"
                    )
                    tk.Label(badge_row, text=cf_lbl, font=FONT_SMALL, bg="#2e1065", fg="#d8b4fe", padx=6, pady=1).pack(side="left", padx=(0, 6))
                meta_txt = f"{pk['size_mb']:.1f} MB · {L('hdp_priority', p=pk['priority'])}"
                if pk["author"]:
                    meta_txt += f" · {pk['author']}"
                ml = tk.Label(badge_row, text=meta_txt, font=FONT_SMALL, bg=c_bg, fg=MUTED)
                ml.pack(side="left", padx=(4, 0))
                meta_lbl_holder.append(ml)

                if pdesc:
                    dl = tk.Label(
                        card,
                        text=pdesc,
                        font=FONT_SMALL,
                        bg=c_bg,
                        fg=MUTED,
                        anchor="w",
                        justify="left",
                        wraplength=sx(740),
                    )
                    dl.pack(fill="x", pady=(4, 0), padx=(sx(50), 0))
                    desc_lbl_holder.append(dl)

            for pk in packs:
                _add_hd_card(pk)

            if prev_y > 0.0:
                hd_canvas.after_idle(lambda y=prev_y: hd_canvas.yview_moveto(y))

        # =====================================================================
        # TAB 2: CHARACTER MODS (.yyhchar -> 100% In-RAM Soft-Patch)
        # =====================================================================
        tab_char = tk.Frame(body_host, bg=BG)
        cm_sub_lbl = tk.Label(
            tab_char,
            text=L("cm_sub"),
            font=FONT_SMALL,
            bg=BG,
            fg=MUTED,
            anchor="w",
            justify="left",
            wraplength=sx(860),
        )
        cm_sub_lbl.pack(fill="x", side="top", padx=16, pady=(8, 4))
        _bind_auto_wrap(dlg, cm_sub_lbl, pad=36)

        cm_batch_bar = tk.Frame(tab_char, bg=CARD2, highlightbackground=BORDER, highlightthickness=1, padx=12, pady=5)
        cm_batch_var = tk.StringVar(value="")
        tk.Label(cm_batch_bar, textvariable=cm_batch_var, font=FONT_SMALL, bg=CARD2, fg=ACCENT_HI, anchor="w").pack(side="left", fill="x", expand=True)
        btn_cm_dis_all = tk.Button(
            cm_batch_bar,
            text=L("mod_btn_disable_all"),
            font=FONT_SMALL,
            bg="#2a3449",
            fg="#fde68a",
            activebackground="#475569",
            activeforeground="white",
            relief="flat",
            padx=9,
            pady=1,
            cursor="hand2",
        )
        btn_cm_dis_all.pack(side="right", padx=(6, 0))
        btn_cm_en_all = tk.Button(
            cm_batch_bar,
            text=L("mod_btn_enable_all"),
            font=FONT_SMALL,
            bg="#155e37",
            fg="#bbf7d0",
            activebackground="#16a34a",
            activeforeground="white",
            relief="flat",
            padx=9,
            pady=1,
            cursor="hand2",
        )
        btn_cm_en_all.pack(side="right")

        cm_canvas, cm_inner = _make_scroll_area(tab_char)

        def _refresh_cm_batch_bar(mods: list[dict[str, Any]]) -> None:
            if not mods:
                if cm_batch_bar.winfo_ismapped():
                    cm_batch_bar.pack_forget()
                return
            dis = set(disabled_char_mods_state)
            on_cnt = sum(1 for m in mods if m["id"] not in dis)
            cm_batch_var.set(L("mod_bar_char", on=on_cnt, tot=len(mods)))
            if not cm_batch_bar.winfo_ismapped():
                cm_batch_bar.pack(fill="x", side="top", padx=16, pady=(2, 4), before=cm_canvas.master)

        def rebuild_char_tab() -> None:
            prev_y = cm_canvas.yview()[0] if cm_inner.winfo_children() else 0.0
            for ch in cm_inner.winfo_children():
                ch.destroy()
            mods = scan_char_mods_launcher()
            cm_ids = {m["id"] for m in mods}
            disabled_char_mods_state[:] = [x for x in disabled_char_mods_state if x in cm_ids]
            disabled_set = set(disabled_char_mods_state)
            if active_char_mod_state["id"] and resolve_char_mod_path(active_char_mod_state["id"]) is None:
                active_char_mod_state["id"] = ""
            _update_header_and_tabs()
            _refresh_cm_batch_bar(mods)

            def _set_all_cm(enable: bool) -> None:
                if enable:
                    disabled_char_mods_state.clear()
                else:
                    disabled_char_mods_state[:] = [m["id"] for m in mods]
                    active_char_mod_state["id"] = ""
                refresh_char_roster_dropdowns(auto_select_mod_for_p1=False)
                persist_current_settings()
                rebuild_char_tab()
                rebuild_subs_list_only()

            btn_cm_en_all.configure(command=lambda: _set_all_cm(True))
            btn_cm_dis_all.configure(command=lambda: _set_all_cm(False))

            if not mods:
                tk.Label(
                    cm_inner,
                    text=L("cm_empty_hint"),
                    font=FONT_SMALL,
                    bg=BG,
                    fg=MUTED,
                    justify="left",
                    wraplength=sx(760),
                ).pack(fill="x", pady=10, padx=4)
                return

            def _add_char_card(m: dict[str, Any]) -> None:
                mid = m["id"]
                is_on_box = {"v": mid not in disabled_set}
                c_bg = CARD if is_on_box["v"] else CARD_OFF
                c_bd = BORDER_ON if is_on_box["v"] else BORDER_OFF

                card = tk.Frame(cm_inner, bg=c_bg, highlightbackground=c_bd, highlightthickness=1, padx=12, pady=8)
                card.pack(fill="x", pady=(0, 8))
                top_row = tk.Frame(card, bg=c_bg)
                top_row.pack(fill="x")

                is_skill_mod = (m.get("project_kind") == "vanilla_mod")
                kind_txt = ("⚡ 技能Mod" if cur_lang != "en" else "⚡ Skill Mod") if is_skill_mod else ("★ 原创角色" if cur_lang != "en" else "★ Fighter")
                kind_bg = "#31234a" if is_skill_mod else "#1a2c47"
                kind_fg = "#d8b4fe" if is_skill_mod else ACCENT_HI

                meta_lbl_holder: list[tk.Label] = []

                def _apply_cm_visual() -> None:
                    on = is_on_box["v"]
                    bg_now = CARD if on else CARD_OFF
                    bd_now = BORDER_ON if on else BORDER_OFF
                    card.configure(bg=bg_now, highlightbackground=bd_now)
                    top_row.configure(bg=bg_now)
                    sw_set(on, bg_now)
                    status_lbl.configure(
                        text=L("mod_status_on") if on else L("mod_status_off"),
                        bg="#133322" if on else "#1e293b",
                        fg=GREEN if on else MUTED,
                    )
                    title_lbl.configure(bg=bg_now, fg=FG if on else MUTED)
                    for ml in meta_lbl_holder:
                        ml.configure(bg=bg_now)

                def _do_toggle_cm() -> None:
                    is_on_box["v"] = not is_on_box["v"]
                    _set_char_mod_enabled(mid, is_on_box["v"])
                    _apply_cm_visual()
                    _refresh_cm_batch_bar(mods)
                    if active_tab["key"] == "subs":
                        rebuild_subs_list_only()

                sw_cvs, sw_set = _create_pill_switch(top_row, is_on_box["v"], c_bg, _do_toggle_cm)
                sw_cvs.pack(side="left", padx=(0, 8))

                status_lbl = tk.Label(
                    top_row,
                    text=L("mod_status_on") if is_on_box["v"] else L("mod_status_off"),
                    font=FONT_SMALL,
                    bg="#133322" if is_on_box["v"] else "#1e293b",
                    fg=GREEN if is_on_box["v"] else MUTED,
                    padx=7,
                    pady=1,
                    cursor="hand2",
                )
                status_lbl.pack(side="left", padx=(0, 6))
                status_lbl.bind("<Button-1>", lambda _e: _do_toggle_cm())

                tk.Label(
                    top_row,
                    text=kind_txt,
                    font=FONT_SMALL,
                    bg=kind_bg,
                    fg=kind_fg,
                    padx=6,
                    pady=1,
                ).pack(side="left", padx=(0, 8))

                title_lbl = tk.Label(
                    top_row,
                    text=f"{m['name']}  v{m['version']}  [{m['kanji'] or mid}]",
                    font=FONT_BOLD,
                    bg=c_bg,
                    fg=FG if is_on_box["v"] else MUTED,
                    anchor="w",
                    cursor="hand2",
                )
                title_lbl.pack(side="left", fill="x", expand=True)
                title_lbl.bind("<Button-1>", lambda _e: _do_toggle_cm())

                def _on_rm_cm() -> None:
                    if not messagebox.askyesno(L("cm_rm_title"), L("cm_rm_msg", name=m["name"]), parent=dlg):
                        return
                    if remove_char_mod_launcher(mid):
                        disabled_char_mods_state[:] = [x for x in disabled_char_mods_state if x != mid]
                        if active_char_mod_state["id"] == mid:
                            active_char_mod_state["id"] = ""
                        persist_current_settings()
                        rebuild_char_tab()
                        rebuild_subs_list_only()
                        refresh_char_roster_dropdowns(auto_select_mod_for_p1=False)

                tk.Button(
                    top_row,
                    text=L("cm_btn_remove"),
                    font=FONT_SMALL,
                    bg="#3a1c28",
                    fg="#fda4af",
                    activebackground=RED,
                    activeforeground="white",
                    relief="flat",
                    padx=9,
                    pady=2,
                    cursor="hand2",
                    command=_on_rm_cm,
                ).pack(side="right", padx=(6, 0))

                meta_txt = (
                    f"{m['title']} · Author: {m['author']} · {m['n_frames']} frames · {m['n_voices']} voices · {m['size_kb']} KB (0 ROM bytes)"
                    if cur_lang == "en"
                    else f"{m['title']} · 作者: {m['author']} · {m['n_frames']} 帧 · {m['n_voices']} 轨配音 · {m['size_kb']} KB (0 字节原版 ROM)"
                )
                ml = tk.Label(card, text=meta_txt, font=FONT_SMALL, bg=c_bg, fg=MUTED, anchor="w")
                ml.pack(fill="x", pady=(4, 0), padx=(sx(50), 0))
                meta_lbl_holder.append(ml)

            for m in mods:
                _add_char_card(m)

            if prev_y > 0.0:
                cm_canvas.after_idle(lambda y=prev_y: cm_canvas.yview_moveto(y))

        # =====================================================================
        # TAB 3: STAGE MODS (.yyhstage -> Custom HD-2D Arenas & Terrain Gimmicks)
        # =====================================================================
        tab_stage = tk.Frame(body_host, bg=BG)
        sm_sub_lbl = tk.Label(
            tab_stage,
            text=L("sm_sub"),
            font=FONT_SMALL,
            bg=BG,
            fg=MUTED,
            anchor="w",
            justify="left",
            wraplength=sx(860),
        )
        sm_sub_lbl.pack(fill="x", side="top", padx=16, pady=(8, 4))
        _bind_auto_wrap(dlg, sm_sub_lbl, pad=36)

        sm_batch_bar = tk.Frame(tab_stage, bg=CARD2, highlightbackground=BORDER, highlightthickness=1, padx=12, pady=5)
        sm_batch_var = tk.StringVar(value="")
        tk.Label(sm_batch_bar, textvariable=sm_batch_var, font=FONT_SMALL, bg=CARD2, fg=ACCENT_HI, anchor="w").pack(side="left", fill="x", expand=True)
        btn_sm_dis_all = tk.Button(
            sm_batch_bar,
            text=L("mod_btn_disable_all"),
            font=FONT_SMALL,
            bg="#2a3449",
            fg="#fde68a",
            activebackground="#475569",
            activeforeground="white",
            relief="flat",
            padx=9,
            pady=1,
            cursor="hand2",
        )
        btn_sm_dis_all.pack(side="right", padx=(6, 0))
        btn_sm_en_all = tk.Button(
            sm_batch_bar,
            text=L("mod_btn_enable_all"),
            font=FONT_SMALL,
            bg="#155e37",
            fg="#bbf7d0",
            activebackground="#16a34a",
            activeforeground="white",
            relief="flat",
            padx=9,
            pady=1,
            cursor="hand2",
        )
        btn_sm_en_all.pack(side="right")

        def _launch_stage_studio() -> None:
            studio_script = ROOT / "stage_studio" / "run_stage_studio.py"
            if not studio_script.is_file():
                messagebox.showinfo(
                    L("sm_btn_studio"),
                    "未检测到 stage_studio/run_stage_studio.py（当前为精简运行包）。如需自制地图，请下载完整工程版。"
                    if cur_lang != "en"
                    else "stage_studio/run_stage_studio.py not found in this portable runtime build.",
                    parent=dlg,
                )
                return
            subprocess.Popen(
                [sys.executable, str(studio_script)],
                cwd=str(ROOT),
                creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
            )

        btn_open_stage_studio = tk.Button(
            sm_batch_bar,
            text="🏯 地图工坊" if cur_lang != "en" else "🏯 Stage Studio",
            font=FONT_SMALL,
            bg="#0f4c5c",
            fg="#99f6e4",
            activebackground="#0d9488",
            activeforeground="white",
            relief="flat",
            padx=10,
            pady=1,
            cursor="hand2",
            command=_launch_stage_studio,
        )
        btn_open_stage_studio.pack(side="right", padx=(0, 8))

        sm_canvas, sm_inner = _make_scroll_area(tab_stage)

        def _refresh_sm_batch_bar(mods: list[dict[str, Any]]) -> None:
            if not mods:
                if sm_batch_bar.winfo_ismapped():
                    sm_batch_bar.pack_forget()
                return
            dis = set(disabled_stage_mods_state)
            on_cnt = sum(1 for m in mods if m["id"] not in dis)
            sm_batch_var.set(L("mod_bar_stage", on=on_cnt, tot=len(mods)))
            if not sm_batch_bar.winfo_ismapped():
                sm_batch_bar.pack(fill="x", side="top", padx=16, pady=(2, 4), before=sm_canvas.master)

        def rebuild_stage_tab() -> None:
            prev_y = sm_canvas.yview()[0] if sm_inner.winfo_children() else 0.0
            for ch in sm_inner.winfo_children():
                ch.destroy()
            mods = scan_stage_mods_launcher()
            sm_ids = {m["id"] for m in mods}
            disabled_stage_mods_state[:] = [x for x in disabled_stage_mods_state if x in sm_ids]
            disabled_set = set(disabled_stage_mods_state)
            _update_header_and_tabs()
            _refresh_sm_batch_bar(mods)

            def _set_all_sm(enable: bool) -> None:
                if enable:
                    disabled_stage_mods_state.clear()
                else:
                    disabled_stage_mods_state[:] = [m["id"] for m in mods]
                refresh_stage_dropdown()
                persist_current_settings()
                rebuild_stage_tab()
                rebuild_subs_list_only()

            btn_sm_en_all.configure(command=lambda: _set_all_sm(True))
            btn_sm_dis_all.configure(command=lambda: _set_all_sm(False))

            if not mods:
                empty_card = tk.Frame(sm_inner, bg=CARD, highlightbackground=BORDER, highlightthickness=1, padx=20, pady=24)
                empty_card.pack(fill="x", pady=10)
                tk.Label(
                    empty_card,
                    text=L("sm_empty_hint"),
                    font=FONT_BODY,
                    bg=CARD,
                    fg=MUTED,
                    justify="center",
                    wraplength=sx(720),
                ).pack(fill="x")
                return

            def _add_stage_card(m: dict[str, Any]) -> None:
                sid = m["id"]
                sname = m["name_en"] if cur_lang == "en" else m["name"]
                sdesc = m["description_en"] if cur_lang == "en" else m["description"]
                is_on_box = {"v": sid not in disabled_set}
                c_bg = CARD if is_on_box["v"] else CARD_OFF
                c_bd = BORDER_ON if is_on_box["v"] else BORDER_OFF

                card = tk.Frame(sm_inner, bg=c_bg, highlightbackground=c_bd, highlightthickness=1, padx=12, pady=8)
                card.pack(fill="x", pady=(0, 8))
                top_row = tk.Frame(card, bg=c_bg)
                top_row.pack(fill="x")
                badge_row = tk.Frame(card, bg=c_bg)
                meta_lbl_holder: list[tk.Label] = []

                def _apply_sm_visual() -> None:
                    on = is_on_box["v"]
                    bg_now = CARD if on else CARD_OFF
                    bd_now = BORDER_ON if on else BORDER_OFF
                    card.configure(bg=bg_now, highlightbackground=bd_now)
                    top_row.configure(bg=bg_now)
                    badge_row.configure(bg=bg_now)
                    sw_set(on, bg_now)
                    status_lbl.configure(
                        text=L("mod_status_on") if on else L("mod_status_off"),
                        bg="#133322" if on else "#1e293b",
                        fg=GREEN if on else MUTED,
                    )
                    title_lbl.configure(bg=bg_now, fg=FG if on else MUTED)
                    for ml in meta_lbl_holder:
                        ml.configure(bg=bg_now)

                def _do_toggle_sm() -> None:
                    is_on_box["v"] = not is_on_box["v"]
                    _set_stage_mod_enabled(sid, is_on_box["v"])
                    _apply_sm_visual()
                    _refresh_sm_batch_bar(mods)
                    if active_tab["key"] == "subs":
                        rebuild_subs_list_only()

                sw_cvs, sw_set = _create_pill_switch(top_row, is_on_box["v"], c_bg, _do_toggle_sm)
                sw_cvs.pack(side="left", padx=(0, 8))

                status_lbl = tk.Label(
                    top_row,
                    text=L("mod_status_on") if is_on_box["v"] else L("mod_status_off"),
                    font=FONT_SMALL,
                    bg="#133322" if is_on_box["v"] else "#1e293b",
                    fg=GREEN if is_on_box["v"] else MUTED,
                    padx=7,
                    pady=1,
                    cursor="hand2",
                )
                status_lbl.pack(side="left", padx=(0, 6))
                status_lbl.bind("<Button-1>", lambda _e: _do_toggle_sm())

                tk.Label(
                    top_row,
                    text="🏯 原创地图" if cur_lang != "en" else "🏯 Stage Mod",
                    font=FONT_SMALL,
                    bg="#0f3d4c",
                    fg="#67e8f9",
                    padx=6,
                    pady=1,
                ).pack(side="left", padx=(0, 8))

                title_lbl = tk.Label(
                    top_row,
                    text=f"{sname}  v{m['version']}  [{sid}]",
                    font=FONT_BOLD,
                    bg=c_bg,
                    fg=FG if is_on_box["v"] else MUTED,
                    anchor="w",
                    cursor="hand2",
                )
                title_lbl.pack(side="left", fill="x", expand=True)
                title_lbl.bind("<Button-1>", lambda _e: _do_toggle_sm())

                def _on_select_now() -> None:
                    if not is_on_box["v"]:
                        is_on_box["v"] = True
                        _set_stage_mod_enabled(sid, True)
                        _apply_sm_visual()
                    refresh_stage_dropdown(select_stage_mod_id=sid)
                    persist_current_settings()
                    messagebox.showinfo(
                        L("mods_tab_stage", n=len(mods)),
                        f"已将「{sname}」设为当前对战场地！" if cur_lang != "en" else f"Selected '{sname}' as active battle stage!",
                        parent=dlg,
                    )

                def _on_rm_sm() -> None:
                    if not messagebox.askyesno(L("sm_rm_title"), L("sm_rm_msg", name=sname), parent=dlg):
                        return
                    if remove_stage_mod_launcher(sid):
                        disabled_stage_mods_state[:] = [x for x in disabled_stage_mods_state if x != sid]
                        persist_current_settings()
                        rebuild_stage_tab()
                        rebuild_subs_list_only()
                        refresh_stage_dropdown()

                tk.Button(
                    top_row,
                    text=L("sm_btn_remove"),
                    font=FONT_SMALL,
                    bg="#3a1c28",
                    fg="#fda4af",
                    activebackground=RED,
                    activeforeground="white",
                    relief="flat",
                    padx=9,
                    pady=2,
                    cursor="hand2",
                    command=_on_rm_sm,
                ).pack(side="right", padx=(6, 0))
                tk.Button(
                    top_row,
                    text="设为当前场地" if cur_lang != "en" else "Use Stage",
                    font=FONT_SMALL,
                    bg="#163554",
                    fg="#93c5fd",
                    activebackground=ACCENT,
                    activeforeground="white",
                    relief="flat",
                    padx=9,
                    pady=2,
                    cursor="hand2",
                    command=_on_select_now,
                ).pack(side="right", padx=(6, 0))

                badge_row.pack(fill="x", pady=(4, 0), padx=(sx(50), 0))
                if m["gimmick_count"] > 0:
                    gt = f"⚡ 机关 ×{m['gimmick_count']}" if cur_lang != "en" else f"⚡ Gimmicks ×{m['gimmick_count']}"
                    tk.Label(badge_row, text=gt, font=FONT_SMALL, bg="#332712", fg=GOLD, padx=6, pady=1).pack(side="left", padx=(0, 6))
                if m["weather_type"] and m["weather_type"] != "none":
                    tk.Label(badge_row, text=f"🌦️ {m['weather_type']}", font=FONT_SMALL, bg="#172b4d", fg=ACCENT_HI, padx=6, pady=1).pack(side="left", padx=(0, 6))
                if m["has_bgm"]:
                    tk.Label(badge_row, text="🎵 BGM", font=FONT_SMALL, bg="#2e1065", fg="#d8b4fe", padx=6, pady=1).pack(side="left", padx=(0, 6))
                if m["lane_mode"] != "dual":
                    lt = "🔒 单线" if cur_lang != "en" else "🔒 Single-Lane"
                    tk.Label(badge_row, text=lt, font=FONT_SMALL, bg="#133322", fg=GREEN, padx=6, pady=1).pack(side="left", padx=(0, 6))

                meta_txt = (
                    f"Base #{m['base_stage_id']:02d} · Author: {m['author']} · {m['size_kb']} KB (0 ROM bytes)"
                    if cur_lang == "en"
                    else f"底板 #{m['base_stage_id']:02d} · 作者: {m['author']} · {m['size_kb']} KB (0 字节原版 ROM)"
                )
                ml = tk.Label(badge_row, text=meta_txt, font=FONT_SMALL, bg=c_bg, fg=MUTED, anchor="w")
                ml.pack(side="left", padx=(4, 0))
                meta_lbl_holder.append(ml)

                if sdesc:
                    dl = tk.Label(card, text=sdesc, font=FONT_SMALL, bg=c_bg, fg=MUTED, anchor="w", justify="left", wraplength=sx(740))
                    dl.pack(fill="x", pady=(3, 0), padx=(sx(50), 0))
                    meta_lbl_holder.append(dl)

            for m in mods:
                _add_stage_card(m)

            if prev_y > 0.0:
                sm_canvas.after_idle(lambda y=prev_y: sm_canvas.yview_moveto(y))

        # =====================================================================
        # TAB 4: SUBSCRIPTIONS & ONLINE MOD LIST (Zero Hardcoded URLs!)
        # =====================================================================
        tab_subs = tk.Frame(body_host, bg=BG)
        subs_sub_lbl = tk.Label(
            tab_subs,
            text=L("subs_sub"),
            font=FONT_SMALL,
            bg=BG,
            fg=MUTED,
            anchor="w",
            justify="left",
            wraplength=sx(860),
        )
        subs_sub_lbl.pack(fill="x", side="top", padx=16, pady=(8, 6))
        _bind_auto_wrap(dlg, subs_sub_lbl, pad=36)

        # Subscription URL input row
        url_bar = tk.Frame(tab_subs, bg=CARD, highlightbackground=BORDER, highlightthickness=1, padx=10, pady=8)
        url_bar.pack(fill="x", side="top", padx=16, pady=(0, 6))
        url_var = tk.StringVar(value="")
        ph_text = L("subs_url_placeholder")
        ph_state = {"on": True}
        url_entry = tk.Entry(
            url_bar,
            textvariable=url_var,
            font=FONT_BODY,
            bg=CARD2,
            fg=MUTED,
            insertbackground=FG,
            relief="flat",
            highlightthickness=1,
            highlightbackground="#36496b",
            highlightcolor=ACCENT_HI,
        )
        url_entry.pack(side="left", fill="x", expand=True, ipady=4, padx=(0, 8))
        url_var.set(ph_text)

        def _url_focus_in(_ev: Any = None) -> None:
            if ph_state["on"]:
                ph_state["on"] = False
                url_var.set("")
                url_entry.configure(fg=FG)

        def _url_focus_out(_ev: Any = None) -> None:
            if not url_var.get().strip():
                ph_state["on"] = True
                url_var.set(ph_text)
                url_entry.configure(fg=MUTED)

        url_entry.bind("<FocusIn>", _url_focus_in)
        url_entry.bind("<FocusOut>", _url_focus_out)

        btn_add_sub = tk.Button(
            url_bar,
            text=L("subs_btn_add"),
            font=FONT_BOLD,
            bg="#15803d",
            fg="white",
            activebackground="#16a34a",
            activeforeground="white",
            relief="flat",
            padx=12,
            pady=4,
            cursor="hand2",
        )
        btn_add_sub.pack(side="left", padx=(0, 6))

        btn_refresh_subs = tk.Button(
            url_bar,
            text=L("subs_btn_refresh_all"),
            font=FONT_SMALL,
            bg="#243452",
            fg=FG,
            activebackground=ACCENT,
            activeforeground="white",
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
        )
        btn_refresh_subs.pack(side="left")

        # Saved subscription chips strip
        chips_frame = tk.Frame(tab_subs, bg=BG, padx=16, pady=2)
        chips_frame.pack(fill="x", side="top")

        # Live fetch / download progress banner (hidden when idle)
        prog_frame = tk.Frame(tab_subs, bg="#13223a", highlightbackground="#294878", highlightthickness=1, padx=12, pady=6)
        prog_var = tk.StringVar(value="")
        prog_lbl = tk.Label(prog_frame, textvariable=prog_var, font=FONT_SMALL, bg="#13223a", fg=ACCENT_HI, anchor="w")
        prog_lbl.pack(side="left", fill="x", expand=True)
        prog_bar = ttk.Progressbar(prog_frame, mode="determinate", length=sx(180), maximum=100)
        btn_cancel_dl = tk.Button(
            prog_frame,
            text=L("subs_btn_cancel"),
            font=FONT_SMALL,
            bg="#3b1d26",
            fg="#fca5a5",
            activebackground=RED,
            activeforeground="white",
            relief="flat",
            padx=8,
            pady=1,
            cursor="hand2",
        )

        def _set_subs_banner(msg: str, *, fg_color: str = ACCENT_HI, show_bar: bool = False, pct: float = 0.0, show_cancel: bool = False) -> None:
            if not msg:
                prog_frame.pack_forget()
                return
            prog_var.set(msg)
            prog_lbl.configure(fg=fg_color)
            if show_bar:
                prog_bar.configure(value=max(0.0, min(100.0, pct)))
                if not prog_bar.winfo_ismapped():
                    prog_bar.pack(side="left", padx=(8, 6))
            else:
                if prog_bar.winfo_ismapped():
                    prog_bar.pack_forget()
            if show_cancel:
                if not btn_cancel_dl.winfo_ismapped():
                    btn_cancel_dl.pack(side="right")
            else:
                if btn_cancel_dl.winfo_ismapped():
                    btn_cancel_dl.pack_forget()
            if not prog_frame.winfo_ismapped():
                prog_frame.pack(fill="x", side="top", padx=16, pady=(4, 2), before=subs_canvas.master)

        def _cancel_active_dl() -> None:
            dl_state["cancel"] = True

        btn_cancel_dl.configure(command=_cancel_active_dl)

        subs_canvas, subs_inner = _make_scroll_area(tab_subs)

        def _find_installed_remote_item(item: dict[str, Any]) -> tuple[str, str] | None:
            installed_hd = scan_hd_packs()
            installed_cm = scan_char_mods_launcher()
            installed_sm = scan_stage_mods_launcher()
            hint = _sanitize_pack_id(item.get("pack_id_hint") or "").lower()
            fname_stem = _sanitize_pack_id(Path(str(item.get("filename") or "")).stem).lower()
            item_name = str(item.get("name") or "").strip().lower()
            for p in installed_hd:
                pid_l = p["id"].lower()
                if hint and pid_l == hint:
                    return ("hd_pack", p["id"])
                if fname_stem and (pid_l == fname_stem or fname_stem.replace("-", "_") == pid_l.replace("-", "_")):
                    return ("hd_pack", p["id"])
                if item_name and (p["name"].lower() in item_name or p["name_en"].lower() in item_name):
                    return ("hd_pack", p["id"])
            for m in installed_cm:
                mid_l = m["id"].lower()
                if hint and mid_l == hint:
                    return ("char_mod", m["id"])
                if fname_stem and mid_l == fname_stem:
                    return ("char_mod", m["id"])
                if item_name and m["name"].lower() == item_name:
                    return ("char_mod", m["id"])
            for s in installed_sm:
                sid_l = s["id"].lower()
                if hint and sid_l == hint:
                    return ("stage_mod", s["id"])
                if fname_stem and sid_l == fname_stem:
                    return ("stage_mod", s["id"])
                if item_name and (s["name"].lower() == item_name or s["name_en"].lower() == item_name):
                    return ("stage_mod", s["id"])
            return None

        def _start_download_item(item: dict[str, Any], file_override: dict[str, Any] | None = None) -> None:
            if dl_state["active"]:
                return
            chosen = file_override or item
            dl_url = str(chosen.get("download_url") or item.get("download_url") or "").strip()
            if not dl_url:
                return
            disp_name = str(item.get("name") or chosen.get("filename") or "Mod")
            exp_md5 = str(chosen.get("md5") or item.get("md5") or "")
            exp_sha = str(chosen.get("sha256") or item.get("sha256") or "")
            host = str(item.get("host") or "")

            dl_state["active"] = True
            dl_state["cancel"] = False
            _set_subs_banner(L("subs_dl_start", host=host, name=disp_name), fg_color=ACCENT_HI, show_bar=True, pct=0.0, show_cancel=True)
            rebuild_subs_list_only()

            def _worker() -> None:
                tmp_path: Path | None = None
                try:
                    last_ui_t = [0.0]

                    def _on_prog(got: int, tot: int) -> None:
                        now = time.monotonic()
                        if tot > 0 and got < tot and (now - last_ui_t[0]) < 0.08:
                            return
                        last_ui_t[0] = now
                        got_mb = got / (1024.0 * 1024.0)
                        if tot > 0:
                            tot_mb = tot / (1024.0 * 1024.0)
                            pct = (got * 100.0) / tot
                            msg = L("subs_dl_prog", name=disp_name, got=got_mb, tot=tot_mb, pct=pct)
                            _safe_ui(lambda m=msg, p=pct: _set_subs_banner(m, fg_color=ACCENT_HI, show_bar=True, pct=p, show_cancel=True))
                        else:
                            msg = L("subs_dl_prog_unk", name=disp_name, got=got_mb)
                            _safe_ui(lambda m=msg: _set_subs_banner(m, fg_color=ACCENT_HI, show_bar=True, pct=50.0, show_cancel=True))

                    tmp_path, detected_kind, char_bytes = ms.download_and_inspect_mod_archive(
                        dl_url,
                        expected_md5=exp_md5,
                        expected_sha256=exp_sha,
                        progress_cb=_on_prog,
                        cancel_check=lambda: bool(dl_state["cancel"]),
                    )
                    _safe_ui(lambda: _set_subs_banner(L("subs_dl_verify"), fg_color=GOLD, show_bar=True, pct=100.0, show_cancel=False))

                    if detected_kind == "stage_mod" and char_bytes is not None:
                        res = install_stage_mod_bytes_launcher(char_bytes, mods_root=STAGE_MODS_DIR)

                        def _done_stage() -> None:
                            dl_state["active"] = False
                            disabled_stage_mods_state[:] = [x for x in disabled_stage_mods_state if x != res["id"]]
                            refresh_stage_dropdown(select_stage_mod_id=res["id"])
                            persist_current_settings()
                            rebuild_stage_tab()
                            rebuild_subs_list_only()
                            _set_subs_banner(
                                L("subs_dl_ok_stage", name=res["name"], kb=res["size_kb"], gims=res["gimmick_count"]),
                                fg_color=GREEN, show_bar=False, show_cancel=False,
                            )

                        _safe_ui(_done_stage)
                    elif detected_kind == "char_mod" and char_bytes is not None:
                        res = install_char_mod_bytes_launcher(char_bytes, mods_root=CHAR_MODS_DIR)

                        def _done_char() -> None:
                            dl_state["active"] = False
                            disabled_char_mods_state[:] = [x for x in disabled_char_mods_state if x != res["id"]]
                            active_char_mod_state["id"] = res["id"]
                            persist_current_settings()
                            rebuild_char_tab()
                            refresh_char_roster_dropdowns(auto_select_mod_for_p1=True)
                            rebuild_subs_list_only()
                            _set_subs_banner(L("subs_dl_ok_char", name=res["name"], kb=res["size_kb"]), fg_color=GREEN, show_bar=False, show_cancel=False)

                        _safe_ui(_done_char)
                    else:
                        info = import_hd_pack_zip(tmp_path, lang=cur_lang)

                        def _done_hd() -> None:
                            dl_state["active"] = False
                            if info["id"] not in enabled_hd_packs_state:
                                enabled_hd_packs_state.append(info["id"])
                            persist_current_settings()
                            rebuild_hd_tab()
                            rebuild_subs_list_only()
                            layers = _format_pack_layers(info["stages_cnt"], info["portraits_cnt"], info["l4_fighters_cnt"])
                            dn = info["name_en"] if cur_lang == "en" else info["name"]
                            _set_subs_banner(L("subs_dl_ok_hd", name=dn, layers=layers), fg_color=GREEN, show_bar=False, show_cancel=False)

                        _safe_ui(_done_hd)
                except Exception as exc:
                    err_s = str(exc)

                    def _on_err() -> None:
                        dl_state["active"] = False
                        rebuild_subs_list_only()
                        if "取消" in err_s or "cancelled" in err_s.lower():
                            _set_subs_banner(err_s, fg_color=MUTED, show_bar=False, show_cancel=False)
                        else:
                            _set_subs_banner(err_s, fg_color=RED, show_bar=False, show_cancel=False)
                            messagebox.showerror(L("subs_dl_err_title"), L("subs_dl_err_msg", name=disp_name, exc=err_s), parent=dlg)

                    _safe_ui(_on_err)
                finally:
                    if tmp_path is not None:
                        try:
                            tmp_path.unlink(missing_ok=True)
                        except Exception:
                            pass

            threading.Thread(target=_worker, daemon=True, name="ModDownloadWorker").start()

        def rebuild_subs_chips() -> None:
            for ch in chips_frame.winfo_children():
                ch.destroy()
            if not mod_subscriptions_state:
                return
            total_items = sum(len((subs_feed_cache.get(s["url"]) or {}).get("items") or []) for s in mod_subscriptions_state)
            all_sel = selected_sub_filter["url"] == ""
            tk.Button(
                chips_frame,
                text=L("subs_filter_all", n=total_items),
                font=FONT_SMALL,
                bg=ACCENT if all_sel else CARD2,
                fg="white" if all_sel else FG,
                activebackground=ACCENT,
                activeforeground="white",
                relief="flat",
                padx=8,
                pady=2,
                cursor="hand2",
                command=lambda: (selected_sub_filter.__setitem__("url", ""), rebuild_subs_chips(), rebuild_subs_list_only()),
            ).pack(side="left", padx=(0, 6), pady=2)

            for entry in list(mod_subscriptions_state):
                s_url = entry["url"]
                cached = subs_feed_cache.get(s_url) or {}
                s_name = entry.get("name") or cached.get("source_name") or (s_url[:32] + ("…" if len(s_url) > 32 else ""))
                cnt = len(cached.get("items") or [])
                has_err = bool(cached.get("error"))
                is_sel = selected_sub_filter["url"] == s_url

                chip = tk.Frame(chips_frame, bg="#294878" if is_sel else CARD2, padx=2, pady=1)
                chip.pack(side="left", padx=(0, 6), pady=2)
                lbl_txt = f"{s_name} ({'!' if has_err else cnt})"
                tk.Button(
                    chip,
                    text=lbl_txt,
                    font=FONT_SMALL,
                    bg="#294878" if is_sel else CARD2,
                    fg="#fca5a5" if has_err else ("white" if is_sel else FG),
                    activebackground=ACCENT,
                    activeforeground="white",
                    relief="flat",
                    padx=6,
                    pady=1,
                    cursor="hand2",
                    command=lambda u=s_url: (selected_sub_filter.__setitem__("url", u), rebuild_subs_chips(), rebuild_subs_list_only()),
                ).pack(side="left")

                def _rm_sub(u: str = s_url) -> None:
                    if not messagebox.askyesno(L("subs_rm_confirm_title"), L("subs_rm_confirm_msg", url=u), parent=dlg):
                        return
                    mod_subscriptions_state[:] = [x for x in mod_subscriptions_state if x["url"] != u]
                    subs_feed_cache.pop(u, None)
                    if selected_sub_filter["url"] == u:
                        selected_sub_filter["url"] = ""
                    persist_current_settings()
                    _update_header_and_tabs()
                    rebuild_subs_chips()
                    rebuild_subs_list_only()

                tk.Button(
                    chip,
                    text="×",
                    font=FONT_SMALL,
                    bg="#294878" if is_sel else CARD2,
                    fg="#fca5a5",
                    activebackground=RED,
                    activeforeground="white",
                    relief="flat",
                    padx=4,
                    pady=1,
                    cursor="hand2",
                    command=_rm_sub,
                ).pack(side="left")

        def rebuild_subs_list_only() -> None:
            for ch in subs_inner.winfo_children():
                ch.destroy()

            if not mod_subscriptions_state:
                empty_card = tk.Frame(subs_inner, bg=CARD, highlightbackground=BORDER, highlightthickness=1, padx=20, pady=24)
                empty_card.pack(fill="x", pady=10)
                tk.Label(
                    empty_card,
                    text=L("subs_empty"),
                    font=FONT_BODY,
                    bg=CARD,
                    fg=MUTED,
                    justify="left",
                    wraplength=sx(760),
                ).pack(fill="x")
                return

            flt = selected_sub_filter["url"]
            target_entries = [s for s in mod_subscriptions_state if (not flt or s["url"] == flt)]
            shown_items: list[dict[str, Any]] = []
            seen_uids: set[str] = set()
            errors: list[tuple[str, str]] = []
            for entry in target_entries:
                cached = subs_feed_cache.get(entry["url"])
                if not cached:
                    continue
                if cached.get("error"):
                    errors.append((entry["url"], str(cached["error"])))
                for it in cached.get("items") or []:
                    uid = str(it.get("uid") or it.get("download_url") or "")
                    if uid and uid not in seen_uids:
                        seen_uids.add(uid)
                        shown_items.append(it)

            for err_u, err_msg in errors:
                ec = tk.Frame(subs_inner, bg="#2d1720", highlightbackground="#7f1d1d", highlightthickness=1, padx=12, pady=8)
                ec.pack(fill="x", pady=(0, 6))
                tk.Label(ec, text=f"{err_u}\n{L('subs_source_err', exc=err_msg)}", font=FONT_SMALL, bg="#2d1720", fg="#fca5a5", anchor="w", justify="left", wraplength=sx(760)).pack(fill="x")

            if not shown_items:
                if not fetch_state["active"]:
                    tk.Label(
                        subs_inner,
                        text=L("subs_no_items_in_filter"),
                        font=FONT_BODY,
                        bg=BG,
                        fg=MUTED,
                        justify="center",
                        wraplength=sx(720),
                    ).pack(fill="x", pady=28)
                return

            for it in shown_items:
                card = tk.Frame(subs_inner, bg=CARD, highlightbackground=BORDER, highlightthickness=1, padx=12, pady=9)
                card.pack(fill="x", pady=(0, 8))

                top_r = tk.Frame(card, bg=CARD)
                top_r.pack(fill="x")

                kind = str(it.get("kind") or "auto")
                if kind == "hd_pack":
                    k_txt, k_bg, k_fg = L("subs_kind_hd"), "#172b4d", ACCENT_HI
                elif kind == "char_mod":
                    k_txt, k_bg, k_fg = L("subs_kind_char"), "#2e1a47", "#d8b4fe"
                elif kind == "stage_mod":
                    k_txt, k_bg, k_fg = L("subs_kind_stage"), "#0f3d4c", "#67e8f9"
                else:
                    k_txt, k_bg, k_fg = L("subs_kind_auto"), "#332712", GOLD

                tk.Label(top_r, text=k_txt, font=FONT_SMALL, bg=k_bg, fg=k_fg, padx=6, pady=1).pack(side="left", padx=(0, 8))
                title_txt = f"{it['name']}  v{it.get('version') or '1.0'}"
                tk.Label(top_r, text=title_txt, font=FONT_BOLD, bg=CARD, fg=FG, anchor="w").pack(side="left", fill="x", expand=True)

                inst_ref = _find_installed_remote_item(it)
                is_inst = inst_ref is not None
                inst_enabled = False
                if inst_ref is not None:
                    inst_kind, inst_id = inst_ref
                    if inst_kind == "hd_pack":
                        inst_enabled = inst_id in enabled_hd_packs_state
                    elif inst_kind == "stage_mod":
                        inst_enabled = inst_id not in disabled_stage_mods_state
                    else:
                        inst_enabled = inst_id not in disabled_char_mods_state
                file_choices = it.get("files") if isinstance(it.get("files"), list) and len(it.get("files")) > 1 else []
                file_sel_var = tk.StringVar(value="")
                file_map: dict[str, dict[str, Any]] = {}
                if file_choices:
                    for fc in file_choices:
                        sz_s = f" ({fc['size_bytes'] / (1024 * 1024):.1f} MB)" if fc.get("size_bytes") else ""
                        flbl = f"{fc['filename']}{sz_s}"
                        file_map[flbl] = fc
                    file_sel_var.set(next(iter(file_map.keys())))

                def _do_dl(item_obj: dict[str, Any] = it, fvar: tk.StringVar = file_sel_var, fmap: dict[str, dict[str, Any]] = file_map) -> None:
                    override = fmap.get(fvar.get()) if fmap else None
                    _start_download_item(item_obj, override)

                page_url = str(it.get("page_url") or "")
                if page_url:
                    tk.Button(
                        top_r,
                        text=L("subs_btn_open_page"),
                        font=FONT_SMALL,
                        bg=CARD2,
                        fg=MUTED,
                        activebackground="#2b3d5c",
                        activeforeground=FG,
                        relief="flat",
                        padx=8,
                        pady=2,
                        cursor="hand2",
                        command=lambda u=page_url: webbrowser.open(u),
                    ).pack(side="right", padx=(6, 0))

                btn_dl_txt = L("subs_btn_installing") if dl_state["active"] else (L("subs_btn_reinstall") if is_inst else L("subs_btn_install"))
                tk.Button(
                    top_r,
                    text=btn_dl_txt,
                    font=FONT_BOLD,
                    bg="#1e3a5f" if is_inst else "#15803d",
                    fg=ACCENT_HI if is_inst else "white",
                    activebackground=ACCENT if is_inst else "#16a34a",
                    activeforeground="white",
                    relief="flat",
                    padx=12,
                    pady=2,
                    cursor="hand2",
                    state="disabled" if dl_state["active"] else "normal",
                    command=_do_dl,
                ).pack(side="right")

                if inst_ref is not None:
                    def _toggle_from_subs(ref: tuple[str, str] = inst_ref, cur_on: bool = inst_enabled) -> None:
                        rk, rid = ref
                        if rk == "hd_pack":
                            _set_hd_pack_enabled(rid, not cur_on)
                            rebuild_hd_tab()
                        elif rk == "stage_mod":
                            _set_stage_mod_enabled(rid, not cur_on)
                            rebuild_stage_tab()
                        else:
                            _set_char_mod_enabled(rid, not cur_on)
                            rebuild_char_tab()
                        rebuild_subs_list_only()

                    tk.Button(
                        top_r,
                        text=L("mod_btn_disable") if inst_enabled else L("mod_btn_enable"),
                        font=FONT_SMALL,
                        bg="#2a3449" if inst_enabled else "#15803d",
                        fg="#fde68a" if inst_enabled else "white",
                        activebackground="#475569" if inst_enabled else "#16a34a",
                        activeforeground="white",
                        relief="flat",
                        padx=10,
                        pady=2,
                        cursor="hand2",
                        command=_toggle_from_subs,
                    ).pack(side="right", padx=(0, 6))

                meta_parts = []
                if it.get("category"):
                    meta_parts.append(str(it["category"]))
                if it.get("author"):
                    meta_parts.append(str(it["author"]))
                sz_b = int(it.get("size_bytes") or 0)
                if sz_b > 0:
                    meta_parts.append(f"{sz_b / (1024 * 1024):.1f} MB" if sz_b >= 1024 * 1024 else f"{sz_b / 1024.0:.0f} KB")
                if it.get("host"):
                    meta_parts.append(str(it["host"]))
                if it.get("filename"):
                    meta_parts.append(str(it["filename"]))
                meta_row = tk.Frame(card, bg=CARD)
                meta_row.pack(fill="x", pady=(3, 0))
                if is_inst:
                    tk.Label(
                        meta_row,
                        text=L("subs_inst_on") if inst_enabled else L("subs_inst_off"),
                        font=FONT_SMALL,
                        bg="#133322" if inst_enabled else "#262d3d",
                        fg=GREEN if inst_enabled else "#fde68a",
                        padx=6,
                        pady=1,
                    ).pack(side="left", padx=(0, 6))
                tk.Label(meta_row, text=" · ".join(meta_parts), font=FONT_SMALL, bg=CARD, fg=MUTED, anchor="w").pack(side="left", fill="x", expand=True)

                if file_choices:
                    frow = tk.Frame(card, bg=CARD)
                    frow.pack(fill="x", pady=(4, 0))
                    tk.Label(frow, text=L("subs_file_label"), font=FONT_SMALL, bg=CARD, fg=MUTED).pack(side="left", padx=(0, 6))
                    ttk.Combobox(
                        frow,
                        textvariable=file_sel_var,
                        values=list(file_map.keys()),
                        state="readonly",
                        style="Dark.TCombobox",
                        width=54,
                    ).pack(side="left")

                if it.get("summary"):
                    tk.Label(
                        card,
                        text=str(it["summary"]),
                        font=FONT_SMALL,
                        bg=CARD,
                        fg=MUTED,
                        anchor="w",
                        justify="left",
                        wraplength=sx(760),
                    ).pack(fill="x", pady=(4, 0))

        def fetch_subscriptions_async(urls_to_fetch: list[str] | None = None, *, alert_single_error: bool = False) -> None:
            targets = list(urls_to_fetch) if urls_to_fetch is not None else [s["url"] for s in mod_subscriptions_state]
            if not targets:
                rebuild_subs_chips()
                rebuild_subs_list_only()
                return
            fetch_state["active"] = True
            _set_subs_banner(L("subs_loading", done=0, tot=len(targets)), fg_color=ACCENT_HI, show_bar=True, pct=10.0)

            def _worker() -> None:
                tot = len(targets)
                first_err: tuple[str, str] | None = None
                for idx, u in enumerate(targets, start=1):
                    try:
                        res = ms.fetch_subscription_feed(u)
                        subs_feed_cache[u] = res
                        for s in mod_subscriptions_state:
                            if s["url"] == u and res.get("source_name"):
                                s["name"] = str(res["source_name"])
                    except Exception as exc:
                        subs_feed_cache[u] = {"url": u, "source_name": u[:32], "items": [], "error": str(exc)}
                        if first_err is None:
                            first_err = (u, str(exc))
                    pct = (idx * 100.0) / max(1, tot)
                    _safe_ui(lambda d=idx, t=tot, p=pct: _set_subs_banner(L("subs_loading", done=d, tot=t), fg_color=ACCENT_HI, show_bar=True, pct=p))

                def _finish() -> None:
                    fetch_state["active"] = False
                    persist_current_settings()
                    _update_header_and_tabs()
                    rebuild_subs_chips()
                    rebuild_subs_list_only()
                    total_loaded = sum(len((subs_feed_cache.get(s["url"]) or {}).get("items") or []) for s in mod_subscriptions_state)
                    if first_err and alert_single_error:
                        _set_subs_banner(L("subs_source_err", exc=first_err[1]), fg_color=RED)
                        messagebox.showerror(L("subs_err_fetch_title"), L("subs_err_fetch_msg", url=first_err[0], exc=first_err[1]), parent=dlg)
                    else:
                        _set_subs_banner(L("subs_loaded", cnt=total_loaded, src=len(mod_subscriptions_state)), fg_color=GREEN if total_loaded > 0 else MUTED)

                _safe_ui(_finish)

            threading.Thread(target=_worker, daemon=True, name="ModSubFetchWorker").start()

        def do_add_subscription(_ev: Any = None) -> None:
            raw = url_var.get().strip()
            if raw == ph_text or (ph_state["on"] and raw == ph_text):
                raw = ""
            try:
                norm_u = ms.validate_subscription_url(raw)
            except Exception as exc:
                messagebox.showerror(L("subs_err_url_title"), str(exc), parent=dlg)
                return
            if not any(s["url"] == norm_u for s in mod_subscriptions_state):
                mod_subscriptions_state.append({"url": norm_u, "name": ""})
                persist_current_settings()
            selected_sub_filter["url"] = norm_u
            ph_state["on"] = True
            url_var.set(ph_text)
            url_entry.configure(fg=MUTED)
            dlg.focus_set()
            _update_header_and_tabs()
            rebuild_subs_chips()
            fetch_subscriptions_async([norm_u], alert_single_error=True)

        btn_add_sub.configure(command=do_add_subscription)
        url_entry.bind("<Return>", do_add_subscription)
        btn_refresh_subs.configure(command=lambda: fetch_subscriptions_async(None, alert_single_error=False))

        # ---- Tab Switching & Footer Context Buttons ----
        tab_frames = {"hd": tab_hd, "char": tab_char, "stage": tab_stage, "subs": tab_subs}
        ctx_btn_frame = tk.Frame(foot, bg=HDR_BG)

        def _do_import_local_any() -> None:
            sel = filedialog.askopenfilename(
                parent=dlg,
                title=L("mods_any_dlg_title"),
                filetypes=[
                    (L("mods_any_dlg_ft1"), "*.zip;*.yyhpack;*.yyhchar;*.yyhstage"),
                    (L("hdp_dlg_ft1"), "*.zip;*.yyhpack"),
                    (L("cm_dlg_ft1"), "*.yyhchar"),
                    (L("sm_dlg_ft1"), "*.yyhstage"),
                    (L("dlg_rom_ft2"), "*.*"),
                ],
            )
            if not sel:
                return
            try:
                kind, info = import_any_mod_archive(Path(sel), lang=cur_lang)
                if kind == "stage_mod":
                    disabled_stage_mods_state[:] = [x for x in disabled_stage_mods_state if x != info["id"]]
                    refresh_stage_dropdown(select_stage_mod_id=info["id"])
                    persist_current_settings()
                    rebuild_stage_tab()
                    rebuild_subs_list_only()
                    switch_tab("stage")
                    messagebox.showinfo(
                        L("sm_import_ok_title"),
                        L("sm_import_ok_msg", name=info["name"], kb=info["size_kb"], gims=info["gimmick_count"]),
                        parent=dlg,
                    )
                elif kind == "char_mod":
                    disabled_char_mods_state[:] = [x for x in disabled_char_mods_state if x != info["id"]]
                    active_char_mod_state["id"] = info["id"]
                    persist_current_settings()
                    rebuild_char_tab()
                    rebuild_subs_list_only()
                    refresh_char_roster_dropdowns(auto_select_mod_for_p1=True)
                    switch_tab("char")
                    messagebox.showinfo(
                        L("cm_import_ok_title"),
                        L("cm_import_ok_msg", name=info["name"], kb=info["size_kb"]),
                        parent=dlg,
                    )
                else:
                    if info["id"] not in enabled_hd_packs_state:
                        enabled_hd_packs_state.append(info["id"])
                    persist_current_settings()
                    rebuild_hd_tab()
                    rebuild_subs_list_only()
                    switch_tab("hd")
                    layers = _format_pack_layers(info["stages_cnt"], info["portraits_cnt"], info["l4_fighters_cnt"])
                    dn = info["name_en"] if cur_lang == "en" else info["name"]
                    messagebox.showinfo(
                        L("hdp_import_ok_title"),
                        L("hdp_import_ok_msg", name=dn, ver=info["version"], layers=layers),
                        parent=dlg,
                    )
            except Exception as exc:
                messagebox.showerror(L("hdp_import_err_title"), L("hdp_import_err_msg", exc=exc), parent=dlg)

        def _open_dir(target_dir: Path) -> None:
            target_dir.mkdir(parents=True, exist_ok=True)
            try:
                if sys.platform == "win32":
                    os.startfile(str(target_dir.resolve()))
            except Exception as exc:
                messagebox.showerror(L("rep_err_dir_title"), str(exc), parent=dlg)

        def _open_studio() -> None:
            studio_script = ROOT / "character_studio" / "run_studio.py"
            if studio_script.exists():
                subprocess.Popen([sys.executable, str(studio_script)], cwd=str(ROOT))
            else:
                messagebox.showinfo(
                    L("cm_btn_studio"),
                    "未检测到 character_studio/run_studio.py（当前为精简运行包）。如需自制角色，请下载完整工程版。"
                    if cur_lang != "en"
                    else "character_studio/run_studio.py not found in this portable runtime build.",
                    parent=dlg,
                )

        def _rebuild_ctx_footer() -> None:
            for ch in ctx_btn_frame.winfo_children():
                ch.destroy()
            tk_key = active_tab["key"]
            if tk_key == "hd":
                tk.Button(ctx_btn_frame, text=L("hdp_btn_folder"), font=FONT_SMALL, bg="#243452", fg=FG, activebackground=ACCENT, activeforeground="white", relief="flat", padx=10, pady=5, cursor="hand2", command=lambda: _open_dir(HD_PACKS_DIR)).pack(side="left", padx=(8, 0))
                tk.Button(ctx_btn_frame, text=L("hdp_btn_refresh"), font=FONT_SMALL, bg="#243452", fg=FG, activebackground=ACCENT, activeforeground="white", relief="flat", padx=10, pady=5, cursor="hand2", command=rebuild_hd_tab).pack(side="left", padx=(8, 0))
            elif tk_key == "char":
                tk.Button(ctx_btn_frame, text=L("cm_btn_studio"), font=FONT_SMALL, bg="#2a2450", fg="#c4b5fd", activebackground="#6d28d9", activeforeground="white", relief="flat", padx=10, pady=5, cursor="hand2", command=_open_studio).pack(side="left", padx=(8, 0))
                tk.Button(ctx_btn_frame, text=L("cm_btn_folder"), font=FONT_SMALL, bg="#243452", fg=FG, activebackground=ACCENT, activeforeground="white", relief="flat", padx=10, pady=5, cursor="hand2", command=lambda: _open_dir(CHAR_MODS_DIR)).pack(side="left", padx=(8, 0))
                tk.Button(ctx_btn_frame, text=L("cm_btn_refresh"), font=FONT_SMALL, bg="#243452", fg=FG, activebackground=ACCENT, activeforeground="white", relief="flat", padx=10, pady=5, cursor="hand2", command=rebuild_char_tab).pack(side="left", padx=(8, 0))
            elif tk_key == "stage":
                tk.Button(ctx_btn_frame, text=L("sm_btn_studio"), font=FONT_SMALL, bg="#0f4c5c", fg="#99f6e4", activebackground="#0d9488", activeforeground="white", relief="flat", padx=10, pady=5, cursor="hand2", command=_launch_stage_studio).pack(side="left", padx=(8, 0))
                tk.Button(ctx_btn_frame, text=L("sm_btn_folder"), font=FONT_SMALL, bg="#243452", fg=FG, activebackground=ACCENT, activeforeground="white", relief="flat", padx=10, pady=5, cursor="hand2", command=lambda: _open_dir(STAGE_MODS_DIR)).pack(side="left", padx=(8, 0))
                tk.Button(ctx_btn_frame, text=L("sm_btn_refresh"), font=FONT_SMALL, bg="#243452", fg=FG, activebackground=ACCENT, activeforeground="white", relief="flat", padx=10, pady=5, cursor="hand2", command=lambda: (rebuild_stage_tab(), refresh_stage_dropdown())).pack(side="left", padx=(8, 0))
            else:
                tk.Button(ctx_btn_frame, text=L("cm_btn_studio"), font=FONT_SMALL, bg="#2a2450", fg="#c4b5fd", activebackground="#6d28d9", activeforeground="white", relief="flat", padx=10, pady=5, cursor="hand2", command=_open_studio).pack(side="left", padx=(8, 0))
                tk.Button(ctx_btn_frame, text=L("sm_btn_studio"), font=FONT_SMALL, bg="#0f4c5c", fg="#99f6e4", activebackground="#0d9488", activeforeground="white", relief="flat", padx=10, pady=5, cursor="hand2", command=_launch_stage_studio).pack(side="left", padx=(8, 0))

        def switch_tab(key: str) -> None:
            active_tab["key"] = key
            for k, fr in tab_frames.items():
                if k == key:
                    fr.pack(fill="both", expand=True)
                else:
                    fr.pack_forget()
            _update_header_and_tabs()
            _rebuild_ctx_footer()
            if key == "subs":
                rebuild_subs_chips()
                rebuild_subs_list_only()
                missing = [s["url"] for s in mod_subscriptions_state if s["url"] not in subs_feed_cache]
                if missing and not fetch_state["active"]:
                    fetch_subscriptions_async(missing, alert_single_error=False)

        for tk_key in tab_order:
            b = tk.Button(
                tab_bar,
                text="",
                font=FONT_BOLD,
                bg=CARD2,
                fg=MUTED,
                relief="flat",
                padx=14,
                pady=6,
                cursor="hand2",
                command=lambda k=tk_key: switch_tab(k),
            )
            b.pack(side="left", padx=(0, 8))
            tab_btns[tk_key] = b

        tk.Button(
            foot,
            text=L("mods_btn_import_any"),
            font=FONT_BOLD,
            bg="#15803d",
            fg="white",
            activebackground="#16a34a",
            activeforeground="white",
            relief="flat",
            padx=14,
            pady=5,
            cursor="hand2",
            command=_do_import_local_any,
        ).pack(side="left")
        ctx_btn_frame.pack(side="left")
        tk.Button(
            foot,
            text=L("hdp_btn_close"),
            font=FONT_BOLD,
            bg=ACCENT,
            fg="white",
            relief="flat",
            padx=16,
            pady=5,
            cursor="hand2",
            command=lambda: (dl_state.__setitem__("cancel", True), dlg.destroy()),
        ).pack(side="right")

        def _on_mousewheel(ev: Any) -> None:
            cvs_map = {"hd": hd_canvas, "char": cm_canvas, "stage": sm_canvas, "subs": subs_canvas}
            c = cvs_map.get(active_tab["key"])
            if c is not None and c.winfo_exists():
                delta = int(-1 * (ev.delta / 120)) if getattr(ev, "delta", 0) else 0
                if delta:
                    c.yview_scroll(delta, "units")

        dlg.bind("<MouseWheel>", _on_mousewheel)
        dlg.protocol("WM_DELETE_WINDOW", lambda: (dl_state.__setitem__("cancel", True), dlg.destroy()))

        rebuild_hd_tab()
        rebuild_char_tab()
        rebuild_stage_tab()
        rebuild_subs_chips()
        rebuild_subs_list_only()
        switch_tab(active_tab["key"])

        dw = min(sx(940), max(740, sw_d - 80))
        dh = min(sx(600), max(480, sh_d - 100))
        dx = max(20, min(sw_d - dw - 20, root.winfo_x() + (root.winfo_width() - dw) // 2))
        dy = max(20, min(sh_d - dh - 40, root.winfo_y() + (root.winfo_height() - dh) // 2))
        dlg.geometry(f"{dw}x{dh}+{dx}+{dy}")

    suppress_persist = {"on": True}

    def _maybe_persist() -> None:
        if not suppress_persist["on"]:
            persist_current_settings()

    def _open_controller_hub(initial_tab: str = "pair") -> None:
        cur_lang = lang_var.get()
        cur_m = mode_var.get()
        cur_seats = roster_by_mode.get(cur_m, default_seats_for_mode(cur_m))

        def _on_hub_save(
            new_kb1: dict[str, str],
            new_kb2: dict[str, str],
            new_pad_def: dict[str, list[str]],
            new_pad_ov: dict[int, dict[str, list[str]]],
            new_seat_devs: dict[int, str],
        ) -> None:
            custom_kb_state.clear()
            custom_kb_state.update(new_kb1)
            custom_kb2_state.clear()
            custom_kb2_state.update(new_kb2)
            custom_pad_state.clear()
            for k, v in new_pad_def.items():
                custom_pad_state[k] = list(v)
            custom_pad_overrides_state.clear()
            for pi, pm in new_pad_ov.items():
                custom_pad_overrides_state[int(pi)] = {k: list(v) for k, v in pm.items()}
            for sl, dk in new_seat_devs.items():
                if sl in cur_seats:
                    cur_seats[sl].device = dk
            rebuild_roster_ui(persist=True)
            persist_current_settings()
            refresh_keymap()
            active_sess = session_holder.get("cur")
            if active_sess is not None:
                live_slot_devs: list[str] | None = None
                if active_sess.mode == cur_m:
                    res_devs, _ = resolve_seat_devices(cur_m, cur_seats, live_pads_state)
                    live_slot_devs = [
                        res_devs.get(si, "kb1")
                        if (si in cur_seats and cur_seats[si].brain_kind == "human")
                        else "none"
                        for si in range(4)
                    ]
                active_sess.push_live_controls(
                    custom_kb=custom_kb_state,
                    custom_kb2=custom_kb2_state,
                    custom_pad=custom_pad_state,
                    custom_pad_overrides=custom_pad_overrides_state,
                    slot_devs=live_slot_devs,
                )

        open_controller_hub_dialog(
            root,
            lang=cur_lang,
            mode=cur_m,
            seats=cur_seats,
            kb1_state=custom_kb_state,
            kb2_state=custom_kb2_state,
            pad_default_state=custom_pad_state,
            pad_overrides_state=custom_pad_overrides_state,
            kb_actions=KB_ACTIONS,
            kb_preset_wasd=KB_PRESET_WASD,
            kb_preset_arrows=KB_PRESET_ARROWS,
            pad_preset_default=PAD_PRESET_DEFAULT,
            pad_preset_triggers=PAD_PRESET_TRIGGERS,
            format_kb_token=format_kb_token,
            format_pad_tokens=format_pad_tokens,
            tk_event_to_bizhawk=tk_event_to_bizhawk,
            get_kb_action_label=get_kb_action_label,
            theme={
                "BG": BG, "HDR_BG": HDR_BG, "CARD": CARD, "CARD2": CARD2, "BORDER": BORDER,
                "FG": FG, "MUTED": MUTED, "ACCENT": ACCENT, "ACCENT_HI": ACCENT_HI,
                "GREEN": GREEN, "GOLD": GOLD, "RED": RED,
                "FONT_H2": FONT_H2, "FONT_BODY": FONT_BODY, "FONT_BOLD": FONT_BOLD,
                "FONT_SMALL": FONT_SMALL, "FONT_MONO": FONT_MONO,
            },
            on_save=_on_hub_save,
            initial_tab=initial_tab,
            apply_icon=_apply_win32_icon,
        )

    def _build_dialog_theme() -> dict[str, Any]:
        return {
            "BG": BG, "HDR_BG": HDR_BG, "CARD": CARD, "CARD2": CARD2, "BORDER": BORDER,
            "FG": FG, "MUTED": MUTED, "ACCENT": ACCENT, "ACCENT_HI": ACCENT_HI,
            "GREEN": GREEN, "GOLD": GOLD, "RED": RED,
            "FONT_TITLE": FONT_TITLE, "FONT_H2": FONT_H2, "FONT_BODY": FONT_BODY,
            "FONT_BOLD": FONT_BOLD, "FONT_SMALL": FONT_SMALL, "FONT_MONO": FONT_MONO,
        }

    def _open_advanced_dialog() -> None:
        open_advanced_settings_dialog(
            root,
            lang=lang_var.get(),
            version=LAUNCHER_VERSION,
            compat_manual_var=compat_manual_var,
            debug_hitboxes_var=debug_hitboxes_var,
            theme=_build_dialog_theme(),
            on_changed=lambda: (refresh_manual_badge(), refresh_takeover_guide(), _maybe_persist()),
            apply_icon=_apply_win32_icon,
        )

    def _open_help_dialog(initial_section: str = "quickstart") -> None:
        open_help_guide_dialog(
            root,
            lang=lang_var.get(),
            version=LAUNCHER_VERSION,
            build_date=LAUNCHER_BUILD_DATE,
            theme=_build_dialog_theme(),
            initial_section=initial_section,
            on_open_advanced=_open_advanced_dialog,
            apply_icon=_apply_win32_icon,
        )

    def _refresh_update_btn() -> None:
        if btn_update is None:
            return
        plan = update_plan_holder.get("plan")
        skipped = str(update_settings_state.get("skipped_version") or "").strip()
        if plan is not None and getattr(plan, "is_newer", False) and str(plan.target_version) != skipped:
            btn_update.configure(
                text=L("btn_update_new", ver=plan.target_version),
                bg="#123828",
                fg=GREEN,
                activebackground="#166534",
                activeforeground="white",
            )
        else:
            btn_update.configure(
                text=L("btn_update_check"),
                bg="#1b2d4b",
                fg=MUTED,
                activebackground=ACCENT,
                activeforeground="white",
            )

    def _save_update_cfg(new_cfg: dict[str, Any]) -> None:
        upd = _get_updater_mod()
        if upd is None:
            return
        update_settings_state.clear()
        update_settings_state.update(upd.normalize_update_settings(new_cfg))
        persist_current_settings()
        _refresh_update_btn()

    def _is_launcher_busy() -> bool:
        if session_holder.get("cur") is not None:
            return True
        rp = replay_proc_holder.get("cur")
        if rp is not None and rp.poll() is None:
            return True
        return False

    def _restart_after_update(_new_ver: str) -> None:
        upd = _get_updater_mod()
        if upd is None:
            return
        persist_current_settings()
        stop_replay_viewer()
        stop_battle()
        _release_single_instance_mutex(mutex_handle)
        try:
            upd.spawn_restarted_launcher(ROOT, lang_var.get(), os.getpid())
        except Exception as exc:
            _console(f"[Updater] Failed to auto-restart launcher: {exc}")
        root.destroy()

    def _open_update_dialog() -> None:
        upd = _get_updater_mod()
        if upd is None:
            return

        def _on_plan(p: Any) -> None:
            update_plan_holder["plan"] = p
            _refresh_update_btn()

        upd.open_update_dialog(
            root,
            root_dir=ROOT,
            current_version=LAUNCHER_VERSION,
            lang=lang_var.get(),
            update_settings=dict(update_settings_state),
            on_save_update_settings=_save_update_cfg,
            is_busy_cb=_is_launcher_busy,
            on_restart_after_update=_restart_after_update,
            cached_plan=update_plan_holder.get("plan"),
            on_plan_updated=_on_plan,
            apply_icon_cb=_apply_win32_icon,
        )

    btn_ctrl_hub.configure(command=lambda: _open_controller_hub("pair"))
    btn_replays.configure(command=open_replay_library_dialog)
    btn_mods_hub.configure(command=open_mods_hub_dialog)
    btn_help.configure(command=lambda: _open_help_dialog("quickstart"))
    if btn_update is not None:
        btn_update.configure(command=_open_update_dialog)
    btn_open_guide.configure(command=lambda: _open_help_dialog("quickstart"))
    btn_advanced.configure(command=_open_advanced_dialog)
    btn_manual_warn.configure(command=_open_advanced_dialog)
    btn_hitbox_badge.configure(command=_open_advanced_dialog)

    def _apply_quick_scenario(brains: tuple[str, ...], devs: tuple[str, ...]) -> None:
        m = mode_var.get()
        active_slots = MODE_ACTIVE_SLOTS.get(m, (0, 3))
        cur_seats = roster_by_mode.setdefault(m, default_seats_for_mode(m))
        for idx, sl in enumerate(active_slots):
            sc = cur_seats.setdefault(sl, SeatConfig(sl))
            if idx < len(brains):
                sc.brain = brains[idx]
            if idx < len(devs):
                sc.device = devs[idx]
        rebuild_roster_ui(persist=True)

    def rebuild_roster_ui(*_, persist: bool = True) -> None:
        cur_lang = lang_var.get()
        is_en = (cur_lang == "en")
        m = mode_var.get()
        if m not in MODE_ACTIVE_SLOTS:
            m = "1v1"
            mode_var.set("1v1")

        # 1. Highlight active Mode Pill
        for mk, b in mode_pill_btns.items():
            if mk == m:
                b.configure(bg=ACCENT, fg="white")
            else:
                b.configure(bg=CARD2, fg=MUTED)

        # 2. Rebuild Quick Scenario Chips for this Mode
        for ch in quick_chips_holder.winfo_children():
            ch.destroy()
        for _sid, zh_t, en_t, brs, dvs in QUICK_SCENARIOS.get(m, ()):
            tk.Button(
                quick_chips_holder,
                text=(en_t if is_en else zh_t),
                font=FONT_SMALL,
                bg="#1d2c48",
                fg=FG,
                activebackground=ACCENT,
                activeforeground="white",
                relief="flat",
                padx=8,
                pady=2,
                cursor="hand2",
                command=lambda b=brs, d=dvs: _apply_quick_scenario(b, d),
            ).pack(side="left", padx=(0, 5))

        # 3. Rebuild Lookup Maps (Characters, Brains, Devices, Styles)
        new_b2k, new_k2b = _build_brain_map(cur_lang)
        brain_label_to_key.clear()
        brain_label_to_key.update(new_b2k)
        brain_key_to_label.clear()
        brain_key_to_label.update(new_k2b)

        new_d2k, new_k2d = _build_dev_map(cur_lang)
        dev_label_to_key.clear()
        dev_label_to_key.update(new_d2k)
        dev_key_to_label.clear()
        dev_key_to_label.update(new_k2d)

        new_s2i, new_i2s = _build_short_style_map(cur_lang)
        style_label_to_id.clear()
        style_label_to_id.update(new_s2i)
        style_id_to_label.clear()
        style_id_to_label.update(new_i2s)

        char_vals = list(char_label_to_id.keys())
        id_to_char_lbl = {cid: lbl for lbl, cid in char_label_to_id.items()}
        brain_vals = list(brain_label_to_key.keys())
        dev_vals = list(dev_label_to_key.keys())
        style_vals = list(style_label_to_id.keys())

        # 4. Rebuild Dynamic 2-Row (1v1) or 4-Row (2v2 / 1v3 / ffa) Seat Matrix
        for ch in seats_table_frame.winfo_children():
            ch.destroy()
        seat_row_widgets.clear()

        cur_seats = roster_by_mode.setdefault(m, default_seats_for_mode(m))
        active_slots = MODE_ACTIVE_SLOTS[m]
        tmeta = TEAM_META.get(m, TEAM_META["1v1"])
        resolved_devs, _ = resolve_seat_devices(m, cur_seats, live_pads_state)

        for r_i, sl in enumerate(active_slots):
            sc = cur_seats.setdefault(sl, SeatConfig(sl))
            row_f = tk.Frame(seats_table_frame, bg=CARD, pady=3)
            row_f.pack(fill="x")
            row_f.columnconfigure(0, minsize=78)
            row_f.columnconfigure(1, weight=3)
            row_f.columnconfigure(2, weight=4)
            row_f.columnconfigure(3, weight=3)

            zh_b, en_b, accent_hex = tmeta.get(sl, (f"{sl + 1}P", f"{sl + 1}P", ACCENT_HI))
            tk.Label(
                row_f,
                text=(en_b if is_en else zh_b),
                font=FONT_BOLD,
                bg=CARD2,
                fg=accent_hex,
                width=9,
                pady=3,
            ).grid(row=0, column=0, sticky="ew", padx=(0, 6))

            # Col 1: Character Dropdown
            var_c = tk.StringVar(value=id_to_char_lbl.get(sc.char_id, char_vals[0]))
            cb_c = ttk.Combobox(row_f, textvariable=var_c, values=char_vals, state="readonly", width=13, font=FONT_SMALL, style="Dark.TCombobox")
            cb_c.grid(row=0, column=1, sticky="ew", padx=(0, 6))

            def _on_char_sel(_ev, slot_i=sl, vc=var_c, w=cb_c) -> None:
                w.selection_clear()
                cur_seats[slot_i].char_id = char_label_to_id.get(vc.get(), "random")
                refresh_takeover_guide()
                _maybe_persist()

            cb_c.bind("<<ComboboxSelected>>", _on_char_sel)

            # Col 2: Brain (Human / Neural AI Version / ROM CPU) Dropdown
            var_b = tk.StringVar(value=brain_key_to_label.get(sc.brain, brain_vals[0]))
            cb_b = ttk.Combobox(row_f, textvariable=var_b, values=brain_vals, state="readonly", width=18, font=FONT_SMALL, style="Dark.TCombobox")
            cb_b.grid(row=0, column=2, sticky="ew", padx=(0, 6))

            def _on_brain_sel(_ev, slot_i=sl, vb=var_b, w=cb_b) -> None:
                w.selection_clear()
                cur_seats[slot_i].brain = brain_label_to_key.get(vb.get(), "human")
                rebuild_roster_ui(persist=True)

            cb_b.bind("<<ComboboxSelected>>", _on_brain_sel)

            # Col 3: Contextual Control (Device picker if Human; clean info pill for AI/ROM CPU, AI style defaults to random!)
            if sc.brain_kind == "human":
                var_d = tk.StringVar(value=dev_key_to_label.get(sc.device, dev_vals[0]))
                cb_d = ttk.Combobox(row_f, textvariable=var_d, values=dev_vals, state="readonly", width=14, font=FONT_SMALL, style="Dark.TCombobox")
                cb_d.grid(row=0, column=3, sticky="ew")

                def _on_dev_sel(_ev, slot_i=sl, vd=var_d, w=cb_d) -> None:
                    w.selection_clear()
                    new_dk = dev_label_to_key.get(vd.get(), "auto")
                    old_dk = cur_seats[slot_i].device
                    if new_dk != "auto":
                        for oth_sl in active_slots:
                            if oth_sl != slot_i and cur_seats[oth_sl].brain_kind == "human" and cur_seats[oth_sl].device == new_dk:
                                cur_seats[oth_sl].device = old_dk if old_dk != new_dk else "auto"
                    cur_seats[slot_i].device = new_dk
                    rebuild_roster_ui(persist=True)

                cb_d.bind("<<ComboboxSelected>>", _on_dev_sel)
                ctx_w = cb_d
            else:
                zh_desc, en_desc = BRAIN_DESC_PILL.get(sc.brain, ("自动随机流派", "Random Style"))
                info_txt = en_desc if is_en else zh_desc
                if sc.brain == "v50_crowd":
                    info_fg = ACCENT_HI
                elif sc.brain == "agile":
                    info_fg = GOLD
                elif sc.brain_kind == "rom_cpu":
                    info_fg = MUTED
                else:
                    info_fg = "#93c5fd"
                ctx_w = tk.Label(row_f, text=info_txt, font=FONT_SMALL, bg=CARD2, fg=info_fg, anchor="center", pady=3)
                ctx_w.grid(row=0, column=3, sticky="ew")

            seat_row_widgets[sl] = {"cb_char": cb_c, "var_char": var_c, "cb_brain": cb_b, "ctx": ctx_w}

        # Show 1v1 Single-Lane option only when 1v1 has at least one V2.5 AI seat
        has_v25_1v1 = (m == "1v1") and any(
            cur_seats[s].brain.startswith("v22_") for s in active_slots if s in cur_seats
        )
        if has_v25_1v1:
            chk_single_lane.pack(side="left", padx=(10, 0))
        else:
            chk_single_lane.pack_forget()

        refresh_takeover_guide()
        refresh_keymap()
        if persist:
            _maybe_persist()

    def apply_language(new_lang: str | None = None, *, persist: bool = True) -> None:
        cur = new_lang if new_lang in I18N else lang_var.get()
        if cur not in I18N:
            cur = "en"
        is_en = (cur == "en")

        sel_st = stage_label_to_id.get(stage_var.get(), "random")

        prev_sup = suppress_persist["on"]
        suppress_persist["on"] = True
        try:
            lang_var.set(cur)
            fam = "Segoe UI" if is_en else "Microsoft YaHei UI"
            for fobj in UI_FONTS:
                fobj.configure(family=fam)

            if cur == "zh":
                btn_lang_zh.configure(bg=ACCENT, fg="white", activebackground=ACCENT, activeforeground="white")
                btn_lang_en.configure(bg=CARD2, fg=MUTED, activebackground="#2b3d5c", activeforeground=FG)
            else:
                btn_lang_en.configure(bg=ACCENT, fg="white", activebackground=ACCENT, activeforeground="white")
                btn_lang_zh.configure(bg=CARD2, fg=MUTED, activebackground="#2b3d5c", activeforeground=FG)

            root.title(L("win_title"))
            hdr_title_lbl.configure(text=L("hdr_title"))
            hdr_sub_lbl.configure(text=L("hdr_sub"))
            btn_help.configure(text=L("btn_help"))
            btn_open_guide.configure(text=L("btn_help_card"))
            _refresh_update_btn()
            btn_advanced.configure(text=L("btn_advanced"))
            btn_manual_warn.configure(text=L("pill_manual_on"))
            btn_hitbox_badge.configure(text=L("pill_hitbox_on"))
            btn_pick_rom.configure(text=L("btn_pick_rom"))
            btn_start.configure(text=L("btn_start"))
            btn_stop.configure(text=L("btn_stop"))
            btn_replays.configure(text=L("btn_replays"))
            bar_hotkeys_lbl.configure(text=L("bar_hotkeys"))

            lbl_card1.configure(
                text=("1. Match Mode & Flexible Seat Roster" if is_en else "一、玩法模式与灵活席位编排（最多 4 人同屏）")
            )
            for mk, zt, et in MATCH_MODES:
                mode_pill_btns[mk].configure(text=(et if is_en else zt))
            lbl_quick.configure(text=("Quick:" if is_en else "快捷组合:"))
            lbl_col_seat.configure(text=("Seat" if is_en else "席位 / 阵营"))
            lbl_col_char.configure(text=("Fighter" if is_en else "参战角色"))
            lbl_col_brain.configure(text=("Player / AI Engine" if is_en else "控制方 / AI 版本"))
            lbl_col_ctx.configure(text=("Controller / Info" if is_en else "控制器 / 说明"))
            chk_single_lane.configure(text=("Single Lane" if is_en else "单线模式 (1v1 V3.0)"))

            lbl_card3.configure(
                text=("2. Controllers, Graphics & Mods" if is_en else "二、多人控制器、画面渲染与 Mods")
            )
            lbl_ctrl_row.configure(text=("Controls:" if is_en else "控制器:"))
            btn_ctrl_hub.configure(
                text=("🎮 Controller Pairing & Keybinds" if is_en else "🎮 多人控制器配对与改键中心")
            )

            new_char_map = _build_char_map(cur)
            char_label_to_id.clear()
            char_label_to_id.update(new_char_map)

            new_stage_map = _build_stage_map(cur)
            stage_label_to_id.clear()
            stage_label_to_id.update(new_stage_map)
            id_to_stage_lbl = {sid: lbl for lbl, sid in new_stage_map.items()}
            new_stage_vals = list(new_stage_map.keys())
            cb_stage.configure(values=new_stage_vals)
            stage_var.set(id_to_stage_lbl.get(sel_st, new_stage_vals[0]))

            lbl_stage.configure(text=L("lbl_stage"))
            lbl_zoom.configure(text=L("lbl_zoom"))
            lbl_render.configure(text=L("lbl_render"))
            chk_hd.configure(text=L("chk_hd"))
            lbl_mods_hub.configure(text=L("lbl_mods_hub"))
            btn_mods_hub.configure(text=L("btn_mods_hub"))
            refresh_mods_summary()
            lbl_misc.configure(text=L("lbl_misc"))
            chk_sound.configure(text=L("chk_sound"))
            chk_replay.configure(text=L("chk_replay"))
            refresh_manual_badge()

            lbl_right1.configure(text=("Current Lineup & Quick Guide" if is_en else "当前对局编排与速览"))
            lbl_right2.configure(text=L("right2_title"))
            tip_lbl.configure(text=L("tip_bottom"))
            takeover_txt.configure(wrap=("word" if is_en else "char"))
            col_w = 11 if is_en else 9
            for _lbl in (lbl_stage, lbl_ctrl_row, lbl_zoom, lbl_render, lbl_mods_hub, lbl_misc):
                _lbl.configure(width=col_w)

            rebuild_roster_ui(persist=False)
            refresh_rom_banner()
            if session_holder["cur"] is None and idle_status.get("key"):
                kw = dict(idle_status.get("kw", {}))
                if idle_status["key"] == "status_rom_green" and rom_state.get("info"):
                    kw["label"] = get_rom_label(rom_state["info"], cur)
                status_var.set(L(idle_status["key"], **kw))
                lbl_status.configure(fg=idle_status["fg"])
        finally:
            suppress_persist["on"] = prev_sup

        if persist:
            _maybe_persist()

    btn_lang_zh.configure(command=lambda: apply_language("zh", persist=True))
    btn_lang_en.configure(command=lambda: apply_language("en", persist=True))

    mode_var.trace_add("write", lambda *_: rebuild_roster_ui(persist=True))
    single_lane_var.trace_add("write", lambda *_: _maybe_persist())
    zoom_var.trace_add("write", lambda *_: _maybe_persist())
    sound_var.trace_add("write", lambda *_: _maybe_persist())
    hd_var.trace_add("write", lambda *_: _maybe_persist())
    compat_manual_var.trace_add("write", lambda *_: (refresh_manual_badge(), refresh_takeover_guide(), _maybe_persist()))
    debug_hitboxes_var.trace_add("write", lambda *_: (refresh_manual_badge(), _maybe_persist()))
    record_replay_var.trace_add("write", lambda *_: _maybe_persist())

    # Periodic lightweight 1.5s hot-plug gamepad detector for main launcher status!
    prev_main_pad_sig = {"sig": tuple(live_pads_state[i]["connected"] for i in range(4))}

    def _poll_main_gamepads() -> None:
        if not root.winfo_exists():
            return
        try:
            fresh = main_pad_poller.poll_all(lang_var.get())
            sig = tuple(fresh[i]["connected"] for i in range(4))
            live_pads_state.clear()
            live_pads_state.update(fresh)
            if sig != prev_main_pad_sig["sig"]:
                prev_main_pad_sig["sig"] = sig
                rebuild_roster_ui(persist=False)
        except Exception:
            pass
        root.after(1500, _poll_main_gamepads)

    def handle_status(info: dict[str, Any]) -> None:
        def _update() -> None:
            st = info.get("state", "")
            idle_status["key"] = ""
            status_var.set(info.get("text", ""))
            if st == "battle":
                lbl_status.configure(fg=GREEN)
            elif st == "error":
                lbl_status.configure(fg=RED)
            elif st == "stopped":
                lbl_status.configure(fg=ACCENT_HI)
                btn_stop.configure(state="disabled")
                session_holder["cur"] = None
                refresh_rom_banner()
            else:
                lbl_status.configure(fg=ACCENT_HI)
        root.after(0, _update)

    def start_battle() -> None:
        if session_holder["cur"] is not None:
            return
        info = rom_state.get("info")
        if not info:
            messagebox.showwarning(L("warn_no_rom_title"), L("warn_no_rom_msg"))
            return

        cur_mode = mode_var.get()
        cur_seats = {
            sl: SeatConfig(sc.slot, sc.char_id, sc.brain, sc.device, sc.style_id)
            for sl, sc in roster_by_mode.get(cur_mode, default_seats_for_mode(cur_mode)).items()
        }
        active_slots = MODE_ACTIVE_SLOTS.get(cur_mode, (0, 3))
        uses_any_char_mod = any(
            str(cur_seats[sl].char_id or "").lower().startswith("mod:")
            for sl in active_slots
            if sl in cur_seats
        )
        if uses_any_char_mod and str(info.get("crc32") or "").upper() not in VERIFIED_ROMS:
            messagebox.showwarning(L("cm_unverified_rom_title"), L("cm_unverified_rom_msg"))
            return
        fresh_pads = main_pad_poller.poll_all(lang_var.get())
        live_pads_state.clear()
        live_pads_state.update(fresh_pads)

        # Verify model files exist for every selected AI seat before launching
        from multi_ai_runtime import resolve_brain_ckpt_and_params
        first_ckpt = ROOT / "models" / "v50_crowd.onnx"
        first_badge = "VS"
        first_preset_key = "v22_pro"
        for sl in active_slots:
            sc = cur_seats.get(sl)
            if sc is not None and sc.brain_kind == "ai":
                try:
                    cp, bg, _ = resolve_brain_ckpt_and_params(ROOT, sc.brain, cur_mode, PRESET_MAP)
                    if not cp.exists():
                        raise FileNotFoundError(str(cp))
                    if first_badge == "VS":
                        first_ckpt = cp
                        first_badge = bg
                        first_preset_key = sc.brain if sc.brain in PRESET_MAP else "v22_pro"
                except Exception as exc:
                    messagebox.showerror(L("err_no_model_title"), L("err_no_model_msg", path=exc))
                    return

        stop_replay_viewer()
        persist_current_settings()
        btn_start.configure(state="disabled", bg="#263248")
        btn_stop.configure(state="normal")
        set_idle_status("status_starting", ACCENT_HI)

        st_val = stage_label_to_id.get(stage_var.get(), "random")

        sess = LiveBattleSession(
            mode=cur_mode,
            ckpt_path=first_ckpt,
            temperature=0.35,
            human_pause=0.0,
            hud_tag=first_badge,
            rom_path=Path(info["abs_path"]),
            rom_crc32=info["crc32"],
            style_id=-1,
            decision_freq=4,
            clean_rules=(cur_mode == "1v1"),
            single_lane=bool(single_lane_var.get()) if cur_mode == "1v1" else False,
            stage=st_val,
            key_scheme="custom",
            custom_kb=custom_kb_state,
            custom_kb2=custom_kb2_state,
            custom_pad=custom_pad_state,
            custom_pad_overrides=custom_pad_overrides_state,
            connected_pads=dict(live_pads_state),
            roster_seats=cur_seats,
            zoom=int(zoom_var.get()),
            sound_on=bool(sound_var.get()),
            hd_renderer=bool(hd_var.get()),
            hd_pack_dirs=resolve_enabled_hd_pack_dirs(enabled_hd_packs_state),
            char_mod_path=None,
            compat_manual=bool(compat_manual_var.get()),
            debug_hitboxes=bool(debug_hitboxes_var.get()),
            preset_key=first_preset_key,
            record_replay=bool(record_replay_var.get()),
            lang=lang_var.get(),
            on_status=handle_status,
        )
        session_holder["cur"] = sess
        sess.start()

    def stop_battle() -> None:
        sess = session_holder.get("cur")
        if sess is not None:
            sess.stop()
            session_holder["cur"] = None
        btn_stop.configure(state="disabled")
        refresh_rom_banner()

    def on_close() -> None:
        persist_current_settings()
        stop_replay_viewer()
        stop_battle()
        root.destroy()

    btn_start.configure(command=start_battle)
    btn_stop.configure(command=stop_battle)
    root.protocol("WM_DELETE_WINDOW", on_close)

    # Startup silent check for Windows VC++ x64 & .NET 4.8 (only prompts if missing!)
    def run_dep_check() -> None:
        missing = check_windows_runtime_deps()
        if not missing:
            return
        cur_lang = lang_var.get()
        if "vc_redist_x64" in missing:
            ok_yes = messagebox.askyesno(L("dep_vc_title"), L("dep_vc_msg"))
            if ok_yes:
                set_idle_status("dep_vc_installing", ACCENT_HI)
                root.update_idletasks()
                ok_inst, msg = install_vc_redist_x64(lang=cur_lang)
                if ok_inst:
                    messagebox.showinfo(L("dep_vc_done_title"), msg)
                    set_idle_status("dep_vc_done_status", GREEN)
                else:
                    messagebox.showwarning(L("dep_vc_fail_title"), L("dep_vc_fail_msg", msg=msg))
        if "dotnet48" in missing:
            messagebox.showwarning(L("dep_net_title"), L("dep_net_msg"))

    # Measure tallest 4-seat mode (2v2) so switching modes NEVER clips bottom bar!
    init_compat_saved = bool(compat_manual_var.get())
    apply_language(init_lang, persist=False)
    mode_var.set("2v2")
    refresh_manual_badge()
    rebuild_roster_ui(persist=False)
    refresh_rom_banner()
    root.update_idletasks()

    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    req_w = max(1080, root.winfo_reqwidth() + 260)
    req_h = max(630, root.winfo_reqheight() + 50)
    win_w = min(req_w, max(940, sw - 70))
    win_h = min(req_h, max(580, sh - 80))
    pos_x = max(20, (sw - win_w) // 2)
    pos_y = max(20, (sh - win_h) // 2)

    # Restore saved mode & entry mode cleanly, then re-enable settings persistence
    mode_var.set(init_mode)
    compat_manual_var.set(init_compat_saved)
    refresh_manual_badge()
    rebuild_roster_ui(persist=False)
    refresh_char_roster_dropdowns(select_mod_id_for_p1=(str(initial_char_mod).strip() if initial_char_mod else None))
    refresh_keymap()
    refresh_rom_banner()
    suppress_persist["on"] = False
    root.after(1500, _poll_main_gamepads)

    root.geometry(f"{win_w}x{win_h}+{pos_x}+{pos_y}")
    root.minsize(min(880, win_w), min(580, win_h))
    root.lift()
    root.attributes("-topmost", True)
    root.after(150, lambda: root.attributes("-topmost", False))
    root.focus_force()

    _console(f"[Launcher] GUI window opened (lang={lang_var.get()})")
    if rom_state.get("info"):
        _console(f"[ROM] Loaded: {get_rom_label(rom_state['info'], lang_var.get())} ({rom_state['info']['name']})")
    else:
        _console("[ROM] No ROM loaded yet — select ROM from the top strip.")

    def start_backend_preload() -> None:
        def _bg() -> None:
            try:
                ensure_ai_backend()
                def _mark_ready() -> None:
                    if session_holder["cur"] is None and rom_state.get("info"):
                        set_idle_status("status_ready", GREEN)
                root.after(0, _mark_ready)
            except Exception as exc:
                err_s = str(exc)
                root.after(0, lambda: set_idle_status("status_engine_fail", RED, exc=err_s))
        threading.Thread(target=_bg, daemon=True).start()

    def start_silent_update_check() -> None:
        upd = _get_updater_mod()
        if upd is None or not bool(update_settings_state.get("auto_check", True)):
            return
        if not str(upd.DEFAULT_PUBLIC_KEY_HEX or "").strip():
            return
        last_ts = float(update_settings_state.get("last_check_ts") or 0.0)
        if last_ts > 0.0 and (time.time() - last_ts) < float(upd.AUTO_CHECK_INTERVAL_SEC):
            return
        srcs = upd.build_source_chain(update_settings_state)
        if not srcs:
            return

        def _bg_upd() -> None:
            try:
                manifest, src_used, sig_info = upd.fetch_verified_manifest(srcs, timeout=5)
                plan = upd.plan_update(ROOT, LAUNCHER_VERSION, manifest, src_used, sig_info)
                signed_mirrors = manifest.get("mirrors") if isinstance(manifest.get("mirrors"), list) else []

                def _apply_bg_res() -> None:
                    if not root.winfo_exists():
                        return
                    update_settings_state["last_check_ts"] = time.time()
                    if signed_mirrors:
                        update_settings_state["learned_mirrors"] = upd.normalize_update_settings(
                            {"learned_mirrors": signed_mirrors}
                        )["learned_mirrors"]
                    persist_current_settings()
                    update_plan_holder["plan"] = plan
                    _refresh_update_btn()

                root.after(0, _apply_bg_res)
            except Exception:
                # Silent by design when offline or unreachable — never disturb the user!
                pass

        threading.Thread(target=_bg_upd, daemon=True).start()

    if post_update_wait > 0:
        set_idle_status("status_updated_ok", GREEN, ver=LAUNCHER_VERSION)
    elif rom_state.get("info"):
        set_idle_status("status_warming", ACCENT_HI)
    else:
        set_idle_status("status_ready_no_rom", ACCENT_HI)

    root.after(80, start_backend_preload)
    root.after(250, run_dep_check)
    if _upd_mod_init is not None:
        root.after(1800, start_silent_update_check)

    root.mainloop()


def main() -> None:
    all_preset_choices = tuple(PRESET_MAP.keys()) + tuple(PRESET_ALIASES.keys())
    ap = argparse.ArgumentParser(description="Yu Yu Hakusho MD Live AI Battle Launcher")
    ap.add_argument("--nogui", action="store_true", help="Run directly from CLI without GUI")
    ap.add_argument("--lang", choices=("zh", "en"), default=None, help="Force UI language (zh or en)")
    ap.add_argument("--default-lang", choices=("zh", "en"), default=None, help="Fallback UI language if no saved preference")
    ap.add_argument("--mode", choices=("1v1", "2v2", "1v3", "ai_vs_ai"), default="1v1")
    ap.add_argument("--preset", choices=all_preset_choices, default="v22_pro")
    ap.add_argument("--rom", type=Path, default=None, help="Path to Mega Drive ROM")
    ap.add_argument("--ckpt", type=Path, default=None)
    ap.add_argument("--temp", type=float, default=None)
    ap.add_argument("--style", type=int, default=-1, help="Style persona (-1=random, 0=rush, 1=zone, 2=trick, 3=counter)")
    ap.add_argument("--decision-freq", type=int, default=None, choices=(4, 8, 12, 16), help="V2.2 Dual-Rate neutral cadence (4/8/12/16f)")
    ap.add_argument("--single-lane", action="store_true", help="V2.2 native Single-Lane mode (disables lane swaps)")
    ap.add_argument("--clean-rules", action="store_true", default=None, help="Force V2.2 community-clean rules (0 DashB / 0 Mv22 / 0 LnTrap)")
    ap.add_argument("--p1-char", type=str, default="random", help="random, role id (14..34), or mod:<id>")
    ap.add_argument("--ai-char", "--p2-char", dest="ai_char", type=str, default="random", help="2P char: random, 14..34, or mod:<id>")
    ap.add_argument("--cp1-char", type=str, default="random", help="4P CP1 char: random, 14..34, or mod:<id>")
    ap.add_argument("--cp2-char", type=str, default="random", help="4P CP2 char: random, 14..34, or mod:<id>")
    ap.add_argument("--cp3-char", type=str, default="random", help="1v3 CP3 char: random, 14..34, or mod:<id>")
    ap.add_argument("--stage", type=str, default="random", help="random, even stage id (0..14), or stage_mod:<id>")
    ap.add_argument("--stage-mod", type=str, default=None, help="Stage Mod ID in stage_mods/ or path to .yyhstage")
    ap.add_argument("--keys", choices=("wasd", "arrows", "custom"), default=None)
    ap.add_argument("--zoom", type=int, default=3)
    ap.add_argument("--nosound", action="store_true")
    ap.add_argument("--hd", dest="hd_renderer", action="store_true", default=_has_hd_client(), help="Use Procedural/Modular HD-2D OpenGL client")
    ap.add_argument("--no-hd", dest="hd_renderer", action="store_false", help="Use classic BizHawk emulator")
    ap.add_argument("--hd-packs", type=str, default=None, help="Semicolon-separated external HD Mod Pack directories (default: saved settings)")
    ap.add_argument("--char-mod", type=str, default=None, help="Character Mod ID in char_mods/ or path to .yyhchar (in-RAM soft-patch on verified official ROM)")
    ap.add_argument("--compat-manual", action="store_true")
    ap.add_argument("--debug-hitboxes", action="store_true", help="Enable real-time 68000 hardware hitbox debug overlay")
    ap.add_argument("--no-replay", action="store_true", help="Disable automatic local replay recording")
    ap.add_argument("--chromeless", action="store_true")
    ap.add_argument("--test-frames", type=int, default=0, help="Auto-exit after N battle frames (for E2E test)")
    ap.add_argument("--post-update-wait", type=int, default=0, help=argparse.SUPPRESS)
    args = ap.parse_args()

    if not args.nogui:
        try:
            _console("[Launcher] Opening Yu Yu Hakusho: Makyou Toitsusen Live AI Launcher...")
            run_gui(
                default_lang=args.default_lang,
                force_lang=args.lang,
                initial_char_mod=args.char_mod,
                post_update_wait=int(args.post_update_wait or 0),
            )
            _console("[Launcher] Closed cleanly.")
        except Exception as exc:
            import traceback
            tb = traceback.format_exc()
            _console(f"[Fatal] Launcher crashed:\n{tb}")
            try:
                LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
                (LOG_PATH.parent / "launcher_error.log").write_text(tb, encoding="utf-8")
            except Exception:
                pass
            try:
                import tkinter as tk
                from tkinter import messagebox
                err_lang = args.lang or args.default_lang or detect_default_lang()
                r = tk.Tk()
                r.withdraw()
                messagebox.showerror(tr(err_lang, "err_startup_title"), f"{exc}\n\n{tb}")
                r.destroy()
            except Exception:
                pass
            sys.exit(1)
        return

    canon_preset = PRESET_ALIASES.get(args.preset, args.preset)
    preset = PRESET_MAP[canon_preset]
    if args.ckpt is not None:
        ckpt_path, hud_tag = args.ckpt, args.ckpt.stem[:10]
    else:
        ckpt_path, hud_tag = preset.resolve_ckpt_and_tag(args.mode)
    temp = preset.temperature if args.temp is None else args.temp

    cli_lang = args.lang or args.default_lang or detect_default_lang()
    settings = load_user_settings()
    if args.rom is not None:
        rom_info = import_rom_file(args.rom, persist_copy=False, lang=cli_lang)
    else:
        rom_info = resolve_saved_rom(settings)
    if not rom_info:
        print("ERROR: No ROM found. Pass --rom <path>.", file=sys.stderr)
        sys.exit(1)

    def cli_status(info: dict[str, Any]) -> None:
        if info.get("state") in ("loading", "launching", "running", "error", "stopped"):
            print(f"[{info['state']}] {info.get('text', '')}", flush=True)

    eff_freq = preset.decision_freq if args.decision_freq is None else int(args.decision_freq)
    eff_clean = (preset.clean_rules if args.ckpt is None else None) if args.clean_rules is None else bool(args.clean_rules)
    saved_kb1 = settings.get("custom_kb") if isinstance(settings.get("custom_kb"), dict) else None
    saved_kb2 = settings.get("custom_kb2") if isinstance(settings.get("custom_kb2"), dict) else None
    saved_pad = settings.get("custom_pad") if isinstance(settings.get("custom_pad"), dict) else None
    saved_pad_ov = settings.get("custom_pad_overrides") if isinstance(settings.get("custom_pad_overrides"), dict) else None
    cli_key_scheme = args.keys if args.keys is not None else ("custom" if saved_kb1 else "wasd")
    sess = LiveBattleSession(
        mode=args.mode,
        ckpt_path=ckpt_path,
        temperature=temp,
        human_pause=preset.human_pause if args.ckpt is None else 0.0,
        hud_tag=hud_tag,
        rom_path=Path(rom_info["abs_path"]),
        rom_crc32=rom_info["crc32"],
        style_id=args.style,
        decision_freq=eff_freq,
        clean_rules=eff_clean,
        single_lane=bool(args.single_lane),
        p1_char=args.p1_char,
        ai_char=args.ai_char,
        cp1_char=args.cp1_char,
        cp2_char=args.cp2_char,
        cp3_char=args.cp3_char,
        stage=(f"stage_mod:{args.stage_mod}" if args.stage_mod else args.stage),
        key_scheme=cli_key_scheme,
        custom_kb=(saved_kb1 if cli_key_scheme == "custom" else None),
        custom_kb2=saved_kb2,
        custom_pad=saved_pad,
        custom_pad_overrides=(
            {int(k): v for k, v in saved_pad_ov.items() if str(k).isdigit() and isinstance(v, dict)}
            if saved_pad_ov else None
        ),
        zoom=args.zoom,
        sound_on=not args.nosound,
        hd_renderer=bool(args.hd_renderer),
        hd_pack_dirs=(
            [Path(x.strip()) for x in args.hd_packs.split(";") if x.strip()]
            if args.hd_packs is not None
            else resolve_enabled_hd_pack_dirs(settings=settings)
        ),
        char_mod_path=(resolve_char_mod_path(args.char_mod) if args.char_mod is not None else None),
        compat_manual=args.compat_manual,
        debug_hitboxes=(bool(args.debug_hitboxes) or bool(settings.get("debug_hitboxes", False))),
        preset_key=canon_preset,
        record_replay=(not args.no_replay),
        min_replay_frames=(30 if args.test_frames > 0 else 180),
        chromeless=args.chromeless,
        test_frames=args.test_frames,
        lang=cli_lang,
        on_status=cli_status,
    )
    sess.start()
    try:
        sess.wait()
    except KeyboardInterrupt:
        sess.stop()
    if sess.error:
        print(f"ERROR: {sess.error}", file=sys.stderr)
        sys.exit(1)
    print(json.dumps(sess.summary, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
