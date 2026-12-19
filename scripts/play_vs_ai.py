# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Real-time 60fps Human vs AI / 2v2 Co-op / 1v3 Takeover Launcher & AI Server.

Launches the unified native Genesis Plus GX + OpenGL 3.3 client (yyh_hd.dll / libyyh_hd.dylib —
supporting HD-2D, Sony PVM CRT, and 1994 Raw Pixel modes with F1 live toggle) and runs our trained
1v1 / 1v3 neural fighter models live on CPU at <2.5ms per 4-frame step. Zero BizHawk dependency.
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

# Fast-path pure shared-library native client runner (hosted inside official Python — zero custom .exe!)
if len(sys.argv) >= 3 and sys.argv[1] == "--run-hd-cfg":
    import ctypes as _ct
    if sys.platform == "win32":
        try:
            _ct.windll.shell32.SetCurrentProcessExplicitAppUserModelID("YYH.AI.BattleLauncher.HD2D")
        except Exception:
            pass
        _hd_lib_name = "yyh_hd.dll"
    elif sys.platform == "darwin":
        _hd_lib_name = "libyyh_hd.dylib"
    else:
        _hd_lib_name = "libyyh_hd.so"
    _hd_dll = ROOT / "hd_client" / "bin" / _hd_lib_name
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

from platform_runtime import resolve_hd_client_lib, resolve_host_python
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
    resolve_seat_devices,
)
from multi_ai_runtime import MultiSeatAIRuntime, seat_to_pad_port

LAUNCHER_VERSION = "3.3.0"
LAUNCHER_BUILD_DATE = "2026-12-11"
ENABLE_ONLINE_UPDATER = True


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
X_DASH_BACK_ACTION: int = 38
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
CHARGE_BALL_ROUTINE: int = 0x132DE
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
    global Z_DASH_FWD_ACTION, X_DASH_BACK_ACTION, FA_THROW_ACTION, HORIZ_MOVE_ACTIONS, FWD_DIR_ACTIONS, DOUBLE_TAP_DASH_WINDOW_FRAMES, CROUCH_B_ACTIONS, DASH_B_BLOCKED_SET
    global DASH_B_LOCKOUT_FRAMES, HUMAN_22_SETTLE_FRAMES, LANE_TRAP_THROW_BLOCKED_SET, LANE_TRAP_THROW_LOCKOUT_FRAMES
    global SKILL_IS_22_GROUND, ROLE_TO_IDX, TIME_FREEZE_ROUTINE, CHARGE_BALL_ROUTINE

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
                X_DASH_BACK_ACTION = int(getattr(yi, "X_DASH_BACK_ACTION", 38))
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
                CHARGE_BALL_ROUTINE = int(getattr(yi, "CHARGE_BALL_ROUTINE", 0x132DE))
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
                X_DASH_BACK_ACTION as _X_DASH_BACK_ACTION,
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
                CHARGE_BALL_ROUTINE as _CHARGE_BALL_ROUTINE,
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
            X_DASH_BACK_ACTION = _X_DASH_BACK_ACTION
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
            CHARGE_BALL_ROUTINE = _CHARGE_BALL_ROUTINE
            _BACKEND_LOADED = True
            _BACKEND_ERROR = None
            _console(f"[AI引擎] 推理引擎初始化完成（耗时 {time.perf_counter() - t0:.2f} 秒），随时可以开战！")
        except Exception as exc:
            _BACKEND_ERROR = f"{type(exc).__name__}: {exc}"
            _console(f"[错误] AI 推理引擎初始化失败：{_BACKEND_ERROR}")
            raise

def _hd_client_lib_path() -> Path:
    if sys.platform == "darwin":
        return ROOT / "hd_client" / "bin" / "libyyh_hd.dylib"
    if sys.platform == "win32":
        return ROOT / "hd_client" / "bin" / "yyh_hd.dll"
    return ROOT / "hd_client" / "bin" / "libyyh_hd.so"


EMULATOR = ROOT / "emulator" / "EmuHawk.exe"
HD_CLIENT_DLL = resolve_hd_client_lib(ROOT)
HD_CLIENT_EXE = ROOT / "hd_client" / "bin" / "yyh_hd.exe"
HD_STATES_DIR = ROOT / "hd_client" / "states"
HD_PACKS_DIR = ROOT / "hd_packs"
APP_ICON_ICO = ROOT / "hd_client" / "assets" / "yyh_icon.ico"
APP_ICON_PNG = ROOT / "hd_client" / "assets" / "yyh_icon.png"


def _has_hd_client() -> bool:
    return HD_CLIENT_DLL.exists() or (sys.platform == "win32" and HD_CLIENT_EXE.exists())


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


def _spawn_hd_client(cfg_path: Path, *, log_path: Path | None = None) -> subprocess.Popen[bytes]:
    """Spawn native OpenGL 3.3 client as pure shared library inside official Python (zero custom .exe)."""
    cflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    stdout_fh = None
    try:
        if log_path is not None:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            stdout_fh = log_path.open("wb")
        if HD_CLIENT_DLL.exists():
            host_py = resolve_host_python()
            return subprocess.Popen(
                [host_py, str(Path(__file__).resolve()), "--run-hd-cfg", str(cfg_path)],
                cwd=str(HD_CLIENT_DLL.parent),
                stdout=stdout_fh,
                stderr=(subprocess.STDOUT if stdout_fh is not None else None),
                creationflags=cflags,
            )
        return subprocess.Popen(
            [str(HD_CLIENT_EXE), "--ai-cfg", str(cfg_path)],
            cwd=str(HD_CLIENT_EXE.parent),
            stdout=stdout_fh,
            stderr=(subprocess.STDOUT if stdout_fh is not None else None),
            creationflags=cflags,
        )
    finally:
        if stdout_fh is not None:
            try:
                stdout_fh.close()
            except Exception:
                pass


def _format_hd_launch_error(rc: int, log_path: Path | None, lang: str = "zh") -> str:
    """Turn early native client exit + stderr log into an actionable user-facing diagnosis."""
    tail = ""
    if log_path is not None and log_path.is_file():
        try:
            lines = [
                ln.strip()
                for ln in log_path.read_text(encoding="utf-8", errors="replace").splitlines()
                if ln.strip()
            ]
            tail = " | ".join(lines[-3:])[:320]
        except Exception:
            tail = ""
    low = tail.lower()
    is_en = str(lang).lower().startswith("en")
    if any(k in low for k in ("opengl 3.3", "sdl_gl_createcontext", "init_gl_resources", "gl33")):
        if is_en:
            return f"OpenGL 3.3 initialization failed (code={rc}). Please install or update your GPU driver. {tail}"
        return f"OpenGL 3.3 渲染初始化失败（退出码 {rc}），请安装或更新显卡驱动后重试。{('详情：' + tail) if tail else ''}"
    if any(k in low for k in ("sdl2", "vcruntime", "msvcp", "winerror 126", "module could not be found")):
        if is_en:
            return f"Native engine DLL failed to load (code={rc}). Please install Microsoft VC++ x64 Redistributable and verify antivirus didn't quarantine hd_client/bin/. {tail}"
        return f"原生游戏引擎 DLL 加载失败（退出码 {rc}），请在「系统指南」安装 VC++ x64 运行库，并确认杀毒软件未误删 hd_client/bin/ 文件。{('详情：' + tail) if tail else ''}"
    if is_en:
        return f"Game client exited unexpectedly before connecting (code={rc}){(': ' + tail) if tail else ''}"
    return f"游戏渲染窗口在连接前异常退出（退出码 {rc}）{('：' + tail) if tail else ''}"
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
    """Fast 5ms check for Microsoft VC++ 2015-2022 x64 Redistributable required by yyh_hd.dll & ONNX Runtime."""
    if sys.platform != "win32":
        return []
    missing: list[str] = []
    try:
        import winreg

        # Check VC++ 2015-2022 x64 Redistributable (BizHawk/.NET 4.8 is no longer required)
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
        "preset_v53_master_title": "V5.3S 全招式宗师 · 4f（体验版）",
        "preset_v53_master_desc": "新一代 13.2M 全 78 招式武道 AI：低抓投依赖、丰富必杀变招与投后空连、专项反憋大灵丸/后撤回身拳/次元刀（55-Agent 天梯 1711 Elo，幻海 1861）。",
        "preset_v53_pro_title": "V5.3A 全招式高手 · 8f（推荐试打）",
        "preset_v53_pro_desc": "新一代全 78 招式 8f 拟人反应档位：丰富技能连段、防后撤回身拳与憋大灵丸全胜，手感更接近真人高手。",
        "preset_v53_veteran_title": "V5.3B 全招式进阶 · 12f",
        "preset_v53_veteran_desc": "新一代全 78 招式 12f 常规人类反应档位，招式华丽、节奏友好。",
        "preset_v53_casual_title": "V5.3C 全招式休闲 · 16f",
        "preset_v53_casual_desc": "新一代全 78 招式 16f 宽松休闲档位，适合轻松试手体验全招式交互。",
        "preset_v35_release_title": "V3.5 巅峰冠军 · 4f（推荐）",
        "preset_v35_release_desc": "新一代旗舰冠军 AI：基于 1,064 局线上真人录像与 6.64 亿步集群强化，385/385 全项目防套路满分，11 角色全面均衡，2P 实战显著超越历代 AI。",
        "preset_v70_release_title": "V3.5 巅峰冠军 · 4f（推荐）",
        "preset_v70_release_desc": "新一代旗舰冠军 AI：基于 1,064 局线上真人录像与 6.64 亿步集群强化，385/385 全项目防套路满分，11 角色全面均衡，2P 实战显著超越历代 AI。",
        "preset_v69_apex_title": "V3.5 巅峰冠军 · 4f（推荐）",
        "preset_v69_apex_desc": "新一代旗舰冠军 AI：基于 1,064 局线上真人录像与 6.64 亿步集群强化，385/385 全项目防套路满分，11 角色全面均衡，2P 实战显著超越历代 AI。",
        "preset_v66a_apex_title": "V6.6A 管线修复候选版 · 4f (T=0.25)",
        "preset_v66a_apex_desc": "13.2M 纯 4f（修复 P2 弱角归属 + 远端 Anchor-KL 0.012 对齐 + GRU 队列门控）：264 局实装 P2 客户端综合得分 56.25% (+17.4 HP，对 V3.0S 65.9% / 对 V6.2 54.5% / 对 V7.1 48.3%)；保留 V6.2 默认与 V6.5 对照供试打比较。",
        "preset_v65_apex_title": "V6.5 长记忆候选版 · 4f（对照）",
        "preset_v65_apex_desc": "13.2M 纯 4f 12.8 秒 BPTT（chunk_len=192）候选权重（对照 V6.2 基线）：17 项固定防套路脚本 185/187 (98.9%，V6.2 历史 187/187)，6 项适应测试 131/132 (99.2%，V6.2 历史 132/132)；双方 T=0.15 低温盲测对 V6.2 53/88 (60.2%)，启动器默认配置与 P2 实装表现正在严格成对核验中。",
        "preset_v71_apex_title": "V7.1 多物种免疫巅峰 · 4f（最新旗舰）",
        "preset_v71_apex_desc": "13.2M 纯 4f 多物种免疫终极融合体（V6.2 × 10个零权重异种/二代猎手 + V7.0 对抗进化）：110局对称单挑击败 V6.2 (51.8%, +18.3HP) / V4.1 (51.8%, +15.0HP) / V3.0F (59.1%, +29.9HP)，67-AI净战榜反超 V6.2，对未见零样本远程考官 U1 胜率 68.2% (+53.6HP) & U2 98.9%，全17项防套路 99.5% 胜率（防桑原次元刀格挡率 44.9%，614局真人次元刀均伤降至历史最低 10.1）。",
        "preset_v70_omni_title": "V7.0 纯零权重全技能新流派 · 4f",
        "preset_v70_omni_desc": "13.2M 100% 纯随机零权重冷启动（0人类数据、0旧权重继承，双Blackwell 5.5h 多物种协同进化）：彻底摆脱旧体系抓投依赖（投技仅 8~13%、技能输出高达 65~73%），防远程弹幕与真人桑原次元刀表现超越旧王者（未见远程考官 U1 70.5%、S3 75.0%、S6 75.0%、17项防次元刀格挡率 50.8% 历史最高、614局真人次元刀防下 45.7% 历史第一），手感极度清爽灵活。",
        "preset_v62_pro_title": "V6.2 天梯清道夫 · 4f",
        "preset_v62_pro_desc": "13.2M 纯 4f 历史总榜 #1 + 净战榜 #1（1868.8 总分 / 1864.9 净分，比 V6.1 暴涨 +48.8 Elo，酎 1967 / 户愚吕弟 1953 / 幻海 1917 / 仙水 1907 四角色突破 1900+）：24 对历史全胜、对无限制 Boss 池 65.2%（打穿 V3.3 61.4% / V6.4 72.7% / V4.1 54.5%）、全 17 项天梯防套路 100% 全胜、防次元刀 42.9% 格挡/0 晕、防绯红 F+A 格挡率 3 倍提升、0.00% 反身废招、1.19% 极低错向。",
        "preset_v61_pro_title": "V6.1 觉醒职业机器 · 4f",
        "preset_v61_pro_desc": "13.2M 纯 4f 觉醒真防御职业机器：0/12796 反身废招、1.65% 错向、全 11 角色零死神经元（桑原次元刀 48/47 实战唤醒 +55.8 Elo）、走位大灵丸硬吃 0 发/防下 4 发（98.6% 防波纪律）、防桑原次元刀格挡率 36.6%/0 晕、57-Agent 榜 1829.7 纯净 #2（54.5% 击败 V4.1 / 63.6% 击败 V3.0F）。",
        "preset_v60_pro_title": "V6.0 巅峰职业机器 · 4f",
        "preset_v60_pro_desc": "13.2M 纯 4f 职业格斗机器：零抓投枷锁、0.00% 反身废招、68000 全 78 招式、跳线/反跳/消波破僵局（57-Agent 榜 1818.1 纯净 #3）。",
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
        "dep_vc_msg": "检测到你的 Windows 缺少微软 Visual C++ 2015–2022 (x64) 运行库，游戏渲染引擎需要它才能启动。\n\n是否立即从微软官网（aka.ms）自动下载、校验官方数字签名并安装？（约 24 MB，无需重启）",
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
        "preset_v53_master_title": "V5.3S All-Round Grandmaster (4f Preview)",
        "preset_v53_master_desc": "Next-gen 13.2M 78-move martial AI: low throw-loop, rich special/combo variety, anti-charge-ball & anti-retreat-punch defense (1711 Elo, Genkai 1861).",
        "preset_v53_pro_title": "V5.3A All-Round Pro (8f · Recommended)",
        "preset_v53_pro_desc": "Next-gen 78-move AI at 8f human reaction pace with rich skill variety and anti-cheese defense.",
        "preset_v53_veteran_title": "V5.3B All-Round Veteran (12f)",
        "preset_v53_veteran_desc": "Next-gen 78-move AI at 12f natural reaction pace.",
        "preset_v53_casual_title": "V5.3C All-Round Casual (16f)",
        "preset_v53_casual_desc": "Next-gen 78-move AI at relaxed 16f casual pace.",
        "preset_v35_release_title": "V3.5 Release Champion (4f · Recommended)",
        "preset_v35_release_desc": "Next-gen flagship 4f AI trained on 1,064 real human ladder replays and 664M self-play steps: 385/385 perfect anti-cheese & adaptation sweep, balanced across all 11 fighters, strong P2-seat dominance.",
        "preset_v70_release_title": "V3.5 Release Champion (4f · Recommended)",
        "preset_v70_release_desc": "Next-gen flagship 4f AI trained on 1,064 real human ladder replays and 664M self-play steps: 385/385 perfect anti-cheese & adaptation sweep, balanced across all 11 fighters, strong P2-seat dominance.",
        "preset_v69_apex_title": "V3.5 Release Champion (4f · Recommended)",
        "preset_v69_apex_desc": "Next-gen flagship 4f AI trained on 1,064 real human ladder replays and 664M self-play steps: 385/385 perfect anti-cheese & adaptation sweep, balanced across all 11 fighters, strong P2-seat dominance.",
        "preset_v66a_apex_title": "V6.6A PipeFix Candidate (4f · T=0.25)",
        "preset_v66a_apex_desc": "13.2M pure-4f (P2 weak-role fix + aligned local/remote Anchor-KL 0.012 + GRU queue-gating): 56.25% (+17.4 HP) across 264 paired P2 client bouts (65.9% vs V3.0S, 54.5% vs V6.2, 48.3% vs V7.1); optional test tier alongside V6.2 default and V6.5.",
        "preset_v65_apex_title": "V6.5 12.8s-BPTT Candidate (4f · Comparison)",
        "preset_v65_apex_desc": "13.2M pure-4f chunk_len=192 (12.8s BPTT) candidate checkpoint for comparison against V6.2 baseline: 185/187 (98.9%) on 17 anti-cheese scripts (V6.2 historical 187/187), 131/132 (99.2%) on 6 adaptation scripts (V6.2 historical 132/132), 53/88 (60.2%) vs V6.2 at symmetric T=0.15; paired P2 client-runtime verification in progress.",
        "preset_v71_apex_title": "V7.1 Multi-Species Apex (4f · Flagship)",
        "preset_v71_apex_desc": "13.2M pure-4f Multi-Species Vaccinated Apex (V6.2 x 10 zero-weight alien species/G2 hunters + V7.0): wins 110-bout symmetric H2H vs V6.2 (51.8%, +18.3 HP), V4.1 (51.8%, +15.0 HP), and V3.0F (59.1%, +29.9 HP); beats V6.2 in 67-AI Clean Elo; 68.2% (+53.6 HP) vs held-out unseen zoner U1 & 98.9% vs U2; 99.5% WR across all 17 anti-cheese suites (44.9% Kuwabara Dim-Sword block; lowest 10.1 avgDmg on real human Dim-Sword replays).",
        "preset_v70_omni_title": "V7.0 Pure Zero-Weight Skill-Flow (4f)",
        "preset_v70_omni_desc": "13.2M 100% pure-random zero-weight fighter (0 human replays, 0 old-world weights, 5.5h Dual-Blackwell multi-species league): breaks free of throw loops (only 8-13% throw, 65-73% special damage), beats even V6.2 against unseen zoner U1 (70.5%), S3/S6 traps (75.0%), 17-suite Dim-Sword block (50.8% all-time high), and real human Dim-Sword fork (45.7% all-time #1).",
        "preset_v62_pro_title": "V6.2 Ladder Apex (4f)",
        "preset_v62_pro_desc": "13.2M pure-4f #1 All-Time Overall & Clean (1868.8 Overall / 1864.9 Clean, +48.8 over V6.1; 4 fighters >1900: Chu 1967, Toguro 1953, Genkai 1917, Sensui 1907): undefeated 24/24 H2H, 65.2% vs UNR Bosses (61.4% V3.3, 72.7% V6.4, 54.5% V4.1), 100% WR across all 17 ladder anti-cheese suites, 42.9% Kuwabara Dim-Sword block / 0 dizzies, 3x anti-F+A block, 0.00% back-turn waste, 1.19% wrong-face.",
        "preset_v61_pro_title": "V6.1 Awakened Pro Machine (4f)",
        "preset_v61_pro_desc": "13.2M pure-4f awakened true-defense pro machine: 0.00% turn-away waste, 1.65% wrong-face, 0 dead skills across all 11 fighters (Kuwabara Dimension Sword awakened +55.8 Elo), 0 giant Rei-Guns eaten / 4 blocked (98.6% guard discipline), 36.6% Kuwabara Dim-Sword block / 0 dizzies (1829.7 Clean #2, beats V4.1 54.5% & V3.0F 63.6%).",
        "preset_v60_pro_title": "V6.0 Apex Pro Machine (4f)",
        "preset_v60_pro_desc": "13.2M pure-4f pro fighting machine: zero throw handicaps, 0.00% turn-away waste, all 78 moves, agile lane/clash evasion (1818.1 Clean #3).",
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
        "dep_vc_msg": "The native game engine requires Microsoft Visual C++ 2015–2022 Redistributable (x64).\n\nDownload, verify Microsoft signature from aka.ms, and install automatically? (~24 MB, no reboot)",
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
    online_type = str(item.get("online_match_type") or "").strip().lower()
    if mode == "ai_vs_ai":
        mode_s = tr(lang, "rep_mode_ai")
    elif mode in ("4p", "ffa"):
        mode_s = "4P FFA" if lang == "en" else "4人混战"
    elif mode == "3p":
        mode_s = "3P FFA" if lang == "en" else "3人混战"
    else:
        mode_s = mode
    if online_type == "pvp":
        mode_s = f"Ranked {mode_s}" if lang == "en" else f"天梯 {mode_s}"
    elif online_type == "pve":
        mode_s = f"Ranked AI {mode_s}" if lang == "en" else f"天梯AI {mode_s}"
    elif online_type == "room":
        mode_s = f"Online {mode_s}" if lang == "en" else f"联机 {mode_s}"
    elif online_type == "lan":
        mode_s = f"LAN {mode_s}" if lang == "en" else f"局域网 {mode_s}"

    # Dynamic matchup formatting from saved slots & teams so replays render cleanly in any UI language!
    slots = item.get("slots")
    pnames = item.get("player_names")
    if isinstance(slots, list) and len(slots) >= 4 and any(slots):
        nm = lambda idx: (_rom_idx_en_name(idx) if lang == "en" else _rom_idx_cn_name(idx))
        if (
            mode == "1v1"
            and isinstance(pnames, list)
            and len(pnames) >= 2
            and pnames[0]
            and pnames[1]
            and slots[0]
            and slots[3]
        ):
            matchup_s = f"{nm(slots[0])} ({pnames[0]}) vs {nm(slots[3])} ({pnames[1]})"
        else:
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
    DifficultyPreset(
        key="v35_release",
        title="V3.5 巅峰冠军 · 4f",
        desc="新一代旗舰冠军 AI：1,064 局线上真人录像 + 6.64 亿步集群强化，385/385 全防套路满分，全面压制历代 AI。",
        ckpt_rel="logs/v50-1v3-20261128/v50_1v3_mac_best.pt",
        duel_ckpt_rel="models/v70_release/v70_release_slim.pt",
        duel_fallback_ckpt_rel="models/v70_release/v70_release_fp32.pt",
        onnx_rel="models/v50_crowd.onnx",
        duel_onnx_rel="models/v35_duel.onnx",
        temperature=0.25,
        human_pause=0.0,
        hud_tag="V5.0",
        duel_hud_tag="V3.5",
        supports_styles=True,
        decision_freq=4,
        clean_rules=True,
    ),
)
PRESET_MAP: dict[str, DifficultyPreset] = {p.key: p for p in PRESETS}
# CLI backward-compatible aliases (retired intermediate V5/V6/V7 presets route cleanly to V3.5 Release Champion)
PRESET_ALIASES: dict[str, str] = {
    "v35": "v35_release",
    "v35_apex": "v35_release",
    "v35_champ": "v35_release",
    "v70_release": "v35_release",
    "v70": "v35_release",
    "v70_apex": "v35_release",
    "v70_champ": "v35_release",
    "v69_apex": "v35_release",
    "v69": "v35_release",
    "v69_pro": "v35_release",
    "v69_master": "v35_release",
    "v66a_apex": "v35_release",
    "v66a": "v35_release",
    "v66a_pro": "v35_release",
    "v66_apex": "v35_release",
    "v65_apex": "v35_release",
    "v65_pro": "v35_release",
    "v65_master": "v35_release",
    "v71_apex": "v35_release",
    "v71_master": "v35_release",
    "v71_pro": "v35_release",
    "v70_omni": "v35_release",
    "v70_master": "v35_release",
    "v70_pro": "v35_release",
    "v62_pro": "v35_release",
    "v62_master": "v35_release",
    "v61_pro": "v35_release",
    "v61_master": "v35_release",
    "v60_pro": "v35_release",
    "v60_master": "v35_release",
    "v53_master": "v35_release",
    "v53_pro": "v35_release",
    "v53_veteran": "v35_release",
    "v53_casual": "v35_release",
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
            for cand_dir in (ROOT / "core", ROOT / "release_build" / "core"):
                if (cand_dir / "yyh_infer.py").exists():
                    s_dir = str(cand_dir)
                    if s_dir not in sys.path:
                        sys.path.insert(0, s_dir)
                    break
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
    cfg["FirstBoot"] = False
    cfg["SkipOutdatedOsCheck"] = True
    cfg["SkipSuperuserPrivsCheck"] = True
    cfg["OpposingDirPolicy"] = 1  # Forbid (Neutral SOCD: prevents 1994 MD Port-1 drop & AI/2P hijack!)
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
    """Derive short crisp 3-4 char arcade HUD version tag (e.g. V3.5, V3.0, V3.3, V6.4)."""
    name = ckpt_path.stem.lower()
    if "v35" in name or "v70" in name:
        return "V3.5"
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
    if "v66" in name:
        return "V6.6A"
    if "v65" in name:
        return "V6.5"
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


def save_netplay_local_replays(
    *,
    match: dict[str, Any],
    result_obj: dict[str, Any],
    rom_crc32: str,
    rom_name: str,
    rom_cpu_diff: int = -1,
    min_frames: int = 180,
    round_winners_override: list[int] | None = None,
    round_end_hp_override: list[list[int]] | None = None,
    created_ts: float | None = None,
) -> list[Path]:
    """Archive each played round of an online / ranked / LAN netplay match into local replays/*.yyhrep.gz.

    Each round in yyh_hd.dll netplay starts from a bit-exact `ai_direct_build_match(false)` builder state,
    so slicing `input_log_hex` by `round_start_frames` yields 100% deterministic, immediately playable
    `.yyhrep.gz` replays in the launcher's Replay Library alongside server-side cloud archival.
    """
    import struct as _struct

    in_hex = str(result_obj.get("input_log_hex") or "").strip()
    if not in_hex or len(in_hex) < 16:
        return []
    try:
        raw_in = bytes.fromhex(in_hex)
    except ValueError:
        return []

    mode = str(match.get("mode") or result_obj.get("mode") or "1v1").lower()
    pcnt = int(match.get("player_count") or result_obj.get("player_count") or (2 if mode == "1v1" else 4))
    in_frames_hint = int(result_obj.get("input_frames") or 0)
    if pcnt == 2 and (in_frames_hint <= 0 or len(raw_in) == in_frames_hint * 4):
        src_ports = 2
    elif len(raw_in) == in_frames_hint * 8:
        src_ports = 4
    else:
        src_ports = 4 if pcnt > 2 else 2

    src_stride = src_ports * 2
    total_all = len(raw_in) // src_stride
    if total_all < max(1, int(min_frames)):
        return []

    raw_rs = result_obj.get("round_start_frames") or [0]
    rs_clean: list[int] = []
    for x in raw_rs:
        try:
            v = int(x)
        except Exception:
            continue
        if 0 <= v < total_all and v not in rs_clean:
            rs_clean.append(v)
    rs_clean.sort()
    if not rs_clean or rs_clean[0] != 0:
        rs_clean.insert(0, 0)

    slices: list[tuple[int, int, int]] = []
    for ri, s_f in enumerate(rs_clean):
        e_f = rs_clean[ri + 1] if (ri + 1) < len(rs_clean) else total_all
        if e_f - s_f >= max(1, int(min_frames)):
            slices.append((ri, s_f, e_f))
    if not slices:
        return []

    slots = [int(x) for x in ((list(match.get("slots") or [0, 0, 0, 0]) + [0, 0, 0, 0])[:4])]
    teams = [int(x) for x in ((list(match.get("teams") or ([1, 0, 0, 4] if mode == "1v1" else [1, 1, 2, 2])) + [0, 0, 0, 0])[:4])]
    stage = int(match.get("stage", 6))
    mid = str(match.get("match_id") or result_obj.get("match_id") or "")
    local_seat = int(match.get("local_seat", result_obj.get("local_seat", 0)))
    transport = str(match.get("transport") or result_obj.get("transport") or "relay").lower()
    is_lan = bool(match.get("lan_direct"))
    is_local_ai = (transport == "local_ai")
    is_ranked = bool(match.get("ranked") or result_obj.get("ranked"))
    mtype = "lan" if is_lan else ("pve" if is_local_ai else ("pvp" if is_ranked else "room"))
    res_status = str(result_obj.get("status") or "completed")

    players_list = match.get("players") or []
    pnames_by_seat: dict[int, str] = {}
    for pl in players_list:
        try:
            s_i = int(pl.get("seat", -1))
            if 0 <= s_i < 4 and pl.get("nickname"):
                pnames_by_seat[s_i] = str(pl["nickname"]).strip()
        except Exception:
            pass
    player_names = [pnames_by_seat.get(i, "") for i in range(pcnt)]

    ai_tier_tag = ""
    if is_local_ai:
        if rom_cpu_diff >= 0:
            ai_tier_tag = f"CPU{rom_cpu_diff}"
        else:
            ai_nick = str((match.get("ai_opponent") or {}).get("nickname") or pnames_by_seat.get(1, "")).strip()
            m_tag = re.search(r"(V\d+\.\d+[A-Z]?)", ai_nick, re.IGNORECASE)
            ai_tier_tag = m_tag.group(1).upper() if m_tag else "V3.0"

    if mode == "1v1":
        p2_brain = ("rom_cpu" if rom_cpu_diff >= 0 else "ai") if is_local_ai else "human"
        slot_brains = ["human", "none", "none", p2_brain]
        slot_badges = ["", "", "", ai_tier_tag if (is_local_ai and rom_cpu_diff < 0) else ""]
        ai_ports = [False, bool(is_local_ai and rom_cpu_diff < 0), False, False]
    else:
        port_nz = [0, 0, 0, 0]
        if src_ports == 4:
            for k in range(total_all):
                m0, m1, m2, m3 = _struct.unpack_from("<HHHH", raw_in, k * 8)
                if m0: port_nz[0] += 1
                if m1: port_nz[1] += 1
                if m2: port_nz[2] += 1
                if m3: port_nz[3] += 1
        pl_by_seat = {}
        for pl in players_list:
            try:
                pl_by_seat[int(pl.get("seat", -1))] = pl
            except Exception:
                pass
        slot_brains = ["none", "none", "none", "none"]
        slot_badges = ["", "", "", ""]
        ai_ports = [False, False, False, False]
        for s_i in range(4):
            if slots[s_i] <= 0:
                continue
            pl = pl_by_seat.get(s_i) or {}
            nick = str(pl.get("nickname") or "")
            cfg = pl.get("ai_config") or {}
            is_ai_seat = bool(pl.get("is_ai")) or str(pl.get("player_id") or "").startswith("room_ai_")
            if is_ai_seat:
                is_rom_cpu = (
                    str(cfg.get("kind") or "").lower() == "rom_cpu"
                    or "原版PC" in nick
                    or "原版" in nick
                    or "CPU" in nick.upper()
                    or (src_ports == 4 and port_nz[s_i] == 0)
                )
                if is_rom_cpu:
                    slot_brains[s_i] = "rom_cpu"
                    if "简单" in nick or "EASY" in nick.upper():
                        rom_cpu_diff = 0
                    elif "普通" in nick or "NORMAL" in nick.upper():
                        rom_cpu_diff = 2
                    elif "困难" in nick or "HARD" in nick.upper():
                        rom_cpu_diff = 4
                    elif rom_cpu_diff < 0:
                        rom_cpu_diff = int(cfg.get("rom_diff", 6))
                else:
                    slot_brains[s_i] = "ai"
                    ai_ports[s_i] = True
                    m_tag = re.search(r"(V\d+\.\d+[A-Z]?)", nick, re.IGNORECASE)
                    slot_badges[s_i] = str(cfg.get("tier_badge") or (m_tag.group(1).upper() if m_tag else "AI"))
            else:
                slot_brains[s_i] = "human"

    badge_base = {
        "pvp": "天梯PvP",
        "pve": f"天梯AI·{ai_tier_tag}" if ai_tier_tag else "天梯AI",
        "room": "联机房",
        "lan": "局域网",
    }[mtype]
    file_tag = {
        "pvp": "RankedPvP",
        "pve": f"RankedAI_{ai_tier_tag.replace('.', '')}" if ai_tier_tag else "RankedAI",
        "room": "OnlineRoom",
        "lan": "LAN",
    }[mtype]

    rw_raw = round_winners_override if round_winners_override is not None else (result_obj.get("round_winners") or [])
    rw_list = [int(x) for x in rw_raw]
    rhp_raw = round_end_hp_override if round_end_hp_override is not None else (result_obj.get("round_end_hp") or [])
    rounds_won = result_obj.get("rounds_won") or {}
    match_winner_team = int(result_obj.get("winner_team") or 0)
    final_hp = result_obj.get("final_hp") or []

    # Check if clean sweep (only one team won any round) so legacy JSONs without round_winners still infer accurately
    pos_teams = [int(k) for k, v in rounds_won.items() if int(v or 0) > 0]
    sweep_team = pos_teams[0] if (res_status == "completed" and len(pos_teams) == 1) else -1

    i0, i1, i2, i3 = slots
    matchup_cn = _format_matchup_from_slots(mode, slots, teams, _rom_idx_cn_name)
    if mode == "1v1":
        opp = i3 if i3 > 0 else next((x for x in (i1, i2) if x > 0), 0)
        slug = f"{_rom_idx_en_slug(i0)}_vs_{_rom_idx_en_slug(opp)}"
    elif mode == "2v2":
        ally = next((slots[k] for k in range(1, 4) if slots[k] > 0 and teams[k] == teams[0]), i3)
        slug = f"{_rom_idx_en_slug(i0)}_{_rom_idx_en_slug(ally)}_2v2"
    else:
        slug = f"{_rom_idx_en_slug(i0)}_{mode}"

    REPLAYS_DIR.mkdir(parents=True, exist_ok=True)
    base_ts = float(created_ts) if created_ts is not None else time.time()
    n_rounds = len(slices)
    saved_paths: list[Path] = []

    for out_idx, (ri, s_f, e_f) in enumerate(slices):
        r_no = ri + 1
        r_frames = e_f - s_f
        if src_ports == 2:
            out_buf = bytearray(r_frames * 8)
            for k in range(r_frames):
                m0, m1 = _struct.unpack_from("<HH", raw_in, (s_f + k) * 4)
                _struct.pack_into("<HHHH", out_buf, k * 8, m0, m1, 0, 0)
            frames_bytes = bytes(out_buf)
        else:
            frames_bytes = raw_in[s_f * 8 : e_f * 8]
        frames_b64 = base64.b64encode(frames_bytes).decode("ascii")

        # Determine round winner
        wt = -1
        if ri < len(rw_list) and rw_list[ri] in (0, 1, 2, 3, 4):
            wt = rw_list[ri]
        elif out_idx == n_rounds - 1 and res_status == "completed" and match_winner_team in (1, 2, 3, 4):
            wt = match_winner_team
        elif n_rounds == 1 and match_winner_team in (1, 2, 3, 4):
            wt = match_winner_team
        elif sweep_team in (1, 2, 3, 4):
            wt = sweep_team

        if mode == "1v1":
            if wt == teams[0] and wt > 0:
                result_str = "1P胜"
            elif wt == teams[3] and wt > 0:
                result_str = "2P胜"
            elif wt == 0:
                result_str = "平局"
            elif res_status in ("aborted", "disconnect", "desync", "handshake_timeout") and out_idx == n_rounds - 1:
                result_str = "未完"
            else:
                result_str = f"第{r_no}局"
        elif mode == "2v2":
            if wt == teams[0] and wt > 0:
                result_str = "我方胜"
            elif wt > 0:
                result_str = "敌方胜"
            elif wt == 0:
                result_str = "平局"
            else:
                result_str = "未完" if out_idx == n_rounds - 1 else f"第{r_no}局"
        else:
            if wt > 0:
                w_slot = next((si for si in range(4) if teams[si] == wt), 0)
                result_str = f"{w_slot + 1}P胜"
            elif wt == 0:
                result_str = "平局"
            else:
                result_str = "未完" if out_idx == n_rounds - 1 else f"第{r_no}局"

        end_hps: dict[str, int] = {}
        hp_row = rhp_raw[ri] if ri < len(rhp_raw) else (final_hp if out_idx == n_rounds - 1 else [])
        if isinstance(hp_row, list) and len(hp_row) >= 4:
            for si in range(4):
                if slots[si] > 0:
                    end_hps[str(si)] = int(hp_row[si])

        r_ts = base_ts + out_idx
        ai_badge = f"{badge_base} R{r_no}/{n_rounds}" if n_rounds > 1 else badge_base
        payload: dict[str, Any] = {
            "format": "yyh-replay-v1",
            "anchor": "direct_build",
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r_ts)),
            "mode": mode,
            "preset": f"online_{mtype}",
            "ai_badge": ai_badge,
            "model_name": f"netplay_{mtype}",
            "model_sha8": mid[-8:] if mid else "",
            "rom_crc32": rom_crc32,
            "rom_name": rom_name,
            "slots": slots,
            "teams": teams,
            "stage": stage,
            "stage_name": STAGE_ID_TO_NAME.get(stage, f"场地#{stage}"),
            "matchup_cn": matchup_cn,
            "ai_p1_init": False,
            "ai_p2_init": bool(is_local_ai and rom_cpu_diff < 0),
            "flexible_roster": True,
            "rec_ports": 4,
            "rom_diff": int(rom_cpu_diff) if (rom_cpu_diff in (0, 2, 4, 6)) else 6,
            "slot_brains": slot_brains,
            "slot_badges": slot_badges,
            "ai_ports": ai_ports,
            "p1_style": "",
            "p2_style": "",
            "total_frames": r_frames,
            "duration_s": round(r_frames / 60.0, 2),
            "reason": "round_end" if (out_idx < n_rounds - 1 or res_status == "completed") else res_status,
            "result": result_str,
            "end_hps": end_hps,
            "end_digest": [],
            "frames_b64": frames_b64,
            "decisions": [],
            "online_match_id": mid,
            "online_match_type": mtype,
            "local_seat": local_seat,
            "player_names": player_names,
            "round_index": r_no,
            "round_total": n_rounds,
            "rounds_won": rounds_won,
            "desync_detected": bool(result_obj.get("desync_detected", False)),
            "avg_rtt_ms": float(result_obj.get("avg_rtt_ms") or 0.0),
        }

        ts_tag = time.strftime("%Y%m%d_%H%M%S", time.localtime(r_ts))
        res_tag = {
            "1P胜": "P1WIN",
            "2P胜": "P2WIN",
            "3P胜": "P3WIN",
            "4P胜": "P4WIN",
            "我方胜": "WIN",
            "敌方胜": "LOSE",
            "平局": "DRAW",
            "未完": "PARTIAL",
        }.get(result_str, f"R{r_no}")
        mid_short = re.sub(r"[^A-Za-z0-9_-]", "", mid)[-6:]
        mid_part = f"_{mid_short}" if mid_short else ""
        fname = f"{ts_tag}_{mode}_{slug}_{file_tag}{mid_part}_R{r_no}_{res_tag}.yyhrep.gz"
        out_path = REPLAYS_DIR / fname
        suffix_i = 1
        while out_path.exists():
            out_path = REPLAYS_DIR / f"{ts_tag}_{suffix_i}_{mode}_{slug}_{file_tag}{mid_part}_R{r_no}_{res_tag}.yyhrep.gz"
            suffix_i += 1

        tmp_path = out_path.with_suffix(".tmp")
        with gzip.open(tmp_path, "wb", compresslevel=6) as gz:
            gz.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        tmp_path.replace(out_path)
        try:
            os.utime(out_path, (r_ts, r_ts))
        except Exception:
            pass
        saved_paths.append(out_path)
        _console(f"[联机回放] 已自动保存本地回放：{out_path.name}（{out_path.stat().st_size / 1024:.1f} KB，{r_frames / 60.0:.1f}s，{result_str}）")

    _prune_old_replays()
    return saved_paths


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
                    "online_match_id": d.get("online_match_id", ""),
                    "online_match_type": d.get("online_match_type", ""),
                    "local_seat": d.get("local_seat"),
                    "player_names": d.get("player_names"),
                    "round_index": d.get("round_index"),
                    "round_total": d.get("round_total"),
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
    """Launch the unified native OpenGL 3.3 client (HD-2D or 1994 Raw Pixel) in 60fps bit-exact Replay Player mode."""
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

    # Unified native engine plays all direct_build & gpgx_savestate replays (HD-2D or 1994 Raw Pixel!).
    # Only ancient legacy BizHawk Waterbox 'savestate' anchors require a local dev BizHawk installation.
    if anchor == "savestate":
        if not EMULATOR.exists():
            raise RuntimeError(
                "此录像为早期旧版 BizHawk 存档格式（anchor=savestate），当前版本已全面升级为内置原生引擎并移除 BizHawk，无法回放该历史录像。"
            )
    else:
        if not _has_hd_client():
            raise FileNotFoundError(
                f"未找到内置原生游戏引擎（{HD_CLIENT_DLL}），请确认客户端已完整解压且未被杀毒软件误删。"
            )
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
        render_mode = 0 if hd_renderer else 2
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
            f"render_mode={render_mode}",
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
        if hd_renderer:
            eff_packs = list(hd_pack_dirs) if hd_pack_dirs is not None else resolve_enabled_hd_pack_dirs()
            if eff_packs:
                cfg_lines.append("hd_packs=" + ";".join(str(Path(p).resolve()) for p in eff_packs))
        hd_cfg.write_text("\n".join(cfg_lines) + "\n", encoding="utf-8")
        _console(f"[Replay] Launching native OpenGL 3.3 replay viewer -> {replay_path.name} (render_mode={render_mode}, flex={flexible_roster}, ports={rec_ports})")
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
        self.v4_facing_zx = bool(getattr(model, "v4_facing_zx", False)) and not (self.is_crowd or self.is_v5_crowd)
        self.v5_full_moves = bool(getattr(model, "v5_full_moves", False)) and not (self.is_crowd or self.is_v5_crowd)
        self.v60_pro_machine = bool(getattr(model, "v60_pro_machine", False)) and not (self.is_crowd or self.is_v5_crowd)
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
            onnx_hid = V5_HIDDEN if self.is_v5_crowd else int(getattr(model, "actor_hidden", ACTOR_HIDDEN))
            self.onnx_hidden = np.zeros((1, onnx_hid), dtype=np.float32)
            self.base_hidden = None
            self.crowd_hidden = None
            self.v5_hidden = None
        else:
            self.onnx_hidden = None
            base_hid_dim = int(getattr(model, "total_hidden", TOTAL_HIDDEN))
            self.base_hidden = torch.zeros(1, base_hid_dim, dtype=torch.float32)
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
            (o is not None and o[0] != 0 and o[0] != CHARGE_BALL_ROUTINE)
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

        _enc_kw: dict[str, Any] = {}
        if self.v5_full_moves:
            _enc_kw["v5_full_moves"] = True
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
            **_enc_kw,
        )
        same_lane_now = (own[17] < 0) == (foe[17] < 0)
        if n_total_enemies == 1 and (self.clean_rules or self.single_lane) and apply_human_rules_mask is not None:
            _extra_mask_kw: dict[str, Any] = {}
            if self.v60_pro_machine and self.clean_rules:
                dx_mask = abs(int(foe[5]) - int(own[5]))
                facing_toward = ((int(foe[5]) - int(own[5])) * int(own[9])) > 0
                if dx_mask >= 36 and facing_toward:
                    _extra_mask_kw["ban_back_turn_waste"] = True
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
                **_extra_mask_kw,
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
            if self.v4_facing_zx:
                s_pads, _, _ = action_pads(own[1], own[9], s_act, motion=own[11], facing_rel_dash=True)
            else:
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

        need_act = len(self.pad_queue) < STEP_FRAMES
        logits_np = None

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
            if need_act:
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
            if need_act:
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
                    step_frames=0 if first_step else STEP_FRAMES,
                )
                av_np = av_vec[None, :]
                if not self.is_onnx:
                    av_t = torch.from_numpy(av_np)
            if self.num_styles > 0 and self.active_style < 0:
                self.pick_style()
            if need_act:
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
        if need_act:
            self.decisions += 1

        if need_act:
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

            if self.v4_facing_zx:
                pads, skill_name, is_super = action_pads(own[1], own[9], act, motion=own[11], facing_rel_dash=True)
            else:
                pads, skill_name, is_super = action_pads(own[1], own[9], act, motion=own[11])
            self.pad_queue.extend(pads)
            self.prev_action = act
            is_dash_fwd_act = (act == Z_DASH_FWD_ACTION) if self.v4_facing_zx else (act == (Z_DASH_FWD_ACTION if own[9] > 0 else X_DASH_BACK_ACTION))
            if is_dash_fwd_act:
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
    """Manages one live native yyh_hd OpenGL 3.3 process + TCP socket AI inference loop."""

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

            if not _has_hd_client():
                if str(self.lang).lower().startswith("en"):
                    raise FileNotFoundError(
                        f"Native game engine not found ({HD_CLIENT_DLL}). "
                        "Please extract the full archive and ensure antivirus did not quarantine hd_client/bin/."
                    )
                raise FileNotFoundError(
                    f"未找到内置原生游戏引擎（{HD_CLIENT_DLL}），请确认压缩包已完整解压且未被杀毒软件误删。"
                )
            # Unified native engine always runs (BizHawk removed); hd_renderer selects HD-2D (0) vs 1994 Raw Pixel (2)
            use_hd_client = True
            render_mode = 0 if self.hd_renderer else 2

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

            # Unified native OpenGL 3.3 client (HD-2D when hd_renderer=True, 1994 Raw Pixel when hd_renderer=False)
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
            hd_log_path = Path(tempfile.gettempdir()) / f"yyh_hd_battle_{port}.log"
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
                f"render_mode={render_mode}",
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
            active_hd_packs = self.hd_pack_dirs if self.hd_renderer else []
            if active_hd_packs:
                cfg_lines.append("hd_packs=" + ";".join(str(Path(p).resolve()) for p in active_hd_packs))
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
                f"[Launch] Starting native OpenGL 3.3 client -> "
                f"{HD_CLIENT_DLL.name if HD_CLIENT_DLL.exists() else HD_CLIENT_EXE.name} "
                f"(render_mode={render_mode}, packs={len(active_hd_packs)}, flex={use_flex})"
            )
            self._proc = _spawn_hd_client(hd_cfg_path, log_path=hd_log_path)

            # Wait for client TCP handshake while detecting early native process crash immediately
            server.settimeout(0.25)
            accept_deadline = time.monotonic() + 35.0
            conn = None
            while not self._stop_evt.is_set():
                try:
                    conn, _ = server.accept()
                    break
                except socket.timeout:
                    rc_early = self._proc.poll()
                    if rc_early is not None:
                        raise RuntimeError(_format_hd_launch_error(int(rc_early), hd_log_path, self.lang))
                    if time.monotonic() >= accept_deadline:
                        raise TimeoutError("Timed out waiting for native game client handshake (35s)")
            if conn is None:
                return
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
            _console("[Session] Game client closed, returning to launcher.")
            if not self.error:
                if self.saved_replays:
                    self._emit({
                        "state": "stopped",
                        "text": tr(self.lang, "sess_stopped_saved", n=len(self.saved_replays)),
                    })
                else:
                    self._emit({"state": "stopped", "text": tr(self.lang, "sess_stopped")})


# ---- Electron 3.0 Desktop Client Launcher Helper ---------------------------
def launch_electron_client(*, lang: str | None = None) -> int:
    """Launch the unified Electron 3.0 Desktop Client (replaces legacy Tk GUI)."""
    elec_exe = ROOT / "electron_client" / "node_modules" / "electron" / "dist" / "electron.exe"
    elec_app = ROOT / "electron_client"
    if not elec_exe.is_file():
        print(f"ERROR: Electron 3.0 runtime not found: {elec_exe}", file=sys.stderr)
        return 1
    cmd = [str(elec_exe), str(elec_app)]
    if lang in ("zh", "en"):
        cmd.extend(["--lang", lang])
    subprocess.Popen(cmd, cwd=str(elec_app))
    return 0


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
    ap.add_argument("--hd", dest="hd_renderer", action="store_true", default=True, help="Start native client in HD-2D render mode (default)")
    ap.add_argument("--no-hd", dest="hd_renderer", action="store_false", help="Start native client in 1994 Raw Pixel mode (press F1 to toggle)")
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
        req_lang = args.lang or args.default_lang
        raise SystemExit(launch_electron_client(lang=req_lang))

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
