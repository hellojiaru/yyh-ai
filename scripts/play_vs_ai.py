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
import json
import os
import random
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
import zlib
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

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
    global encode_frame, GUARD_ACTION_IDS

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
                STEP_FRAMES as _STEP_FRAMES,
                V2_SKILLS as _V2_SKILLS,
                action_pads as _action_pads,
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
            from yyh.v2.model import FighterNetV2 as _FighterNetV2, TOTAL_HIDDEN as _TOTAL_HIDDEN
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
            _BACKEND_LOADED = True
            _BACKEND_ERROR = None
            _console(f"[AI引擎] 推理引擎初始化完成（耗时 {time.perf_counter() - t0:.2f} 秒），随时可以开战！")
        except Exception as exc:
            _BACKEND_ERROR = f"{type(exc).__name__}: {exc}"
            _console(f"[错误] AI 推理引擎初始化失败：{_BACKEND_ERROR}")
            raise

EMULATOR = ROOT / "emulator" / "EmuHawk.exe"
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
    # Distinguish Left/Right modifiers via keysym first
    if keysym in ("Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R"):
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
        SETTINGS_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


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


def _acquire_single_instance_mutex():
    """Prevent accidental double-click launching two conflicting instances on Windows."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, "Local\\YYH_AI_LiveLauncher_SingleInstance_v1")
        ERROR_ALREADY_EXISTS = 183
        if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
            return False
        return handle
    except Exception:
        return None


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
    (4, "亚空间 (树)"),
    (6, "魔界高原"),
    (8, "入魔洞窟 (仙水)"),
    (10, "幽暗密林"),
    (12, "异次元废墟"),
    (14, "月下荒野"),
)
STAGE_INFO_EN: tuple[tuple[int, str], ...] = (
    (-1, "Random Stage"),
    (0, "Dark Tournament Arena"),
    (2, "Maze Castle"),
    (4, "Subspace (Itsuki)"),
    (6, "Demon World Plateau"),
    (8, "Sensui's Cave"),
    (10, "Dark Forest"),
    (12, "Dimensional Ruins"),
    (14, "Moonlit Wilderness"),
)
VALID_STAGE_IDS = {sid for sid, _ in STAGE_INFO if sid >= 0}


STYLE_INFO: tuple[tuple[int, str, str], ...] = (
    (-1, "随机流派（每局自动切换不同风格）", "RAND"),
    (0, "猛攻压制（贴身快攻、高节奏压迫）", "RUSH"),
    (1, "立回控场（高频技能、换线牵制）", "ZONE"),
    (2, "诡道突袭（高频变招、出其不意）", "TRCK"),
    (3, "铁壁防反（稳健防守、高伤反击）", "CNTR"),
)
STYLE_INFO_EN: tuple[tuple[int, str, str], ...] = (
    (-1, "Random Style (Auto-rotate every match)", "RAND"),
    (0, "Rushdown (Relentless close-range pressure)", "RUSH"),
    (1, "Zoning (Heavy specials & lane control)", "ZONE"),
    (2, "Trickster (Unpredictable mix-ups)", "TRCK"),
    (3, "Counter (Tight guard & heavy punishes)", "CNTR"),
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
        "win_title": "幽游白书 · 魔强统一战 — AI 实战启动器",
        "hdr_title": "幽游白书 · 魔强统一战 — AI 实时实战",
        "hdr_sub": "经典 MD 四人格斗  ·  纯 CPU 60fps 原声对战",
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
        "bar_hotkeys": "F5 秒重开  |  F9 随机换对手与场地  |  F10 显隐底部条  |  F11 暂停/接管 AI",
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
        "preset_pragmatic_title": "最强功利派",
        "preset_pragmatic_desc": "以极限胜率为唯一目标，防反严密、压制不留情面，发挥当前最高实战强度。",
        "preset_agile_title": "顶级灵活派（推荐）",
        "preset_agile_desc": "招式灵动、连招与必杀更富变化，单挑支持切换 4 种格斗流派，贴近人类高手博弈手感。",
        "preset_sparring_title": "进阶陪练",
        "preset_sparring_desc": "基本功扎实但节奏更温和，留有博弈与喘息空间，适合热身与练习连段。",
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
        "chk_sound": "游戏原声",
        "chk_replay": "自动存回放",
        "chk_compat": "手动进局",
        "right1_title": "AI 自动接管与画面标识说明",
        "right2_title": "当前按键速查（键盘 & Xbox/PS 手柄即插即用）",
        "guide_1v1": "• 自动接管：开战后自动进入对局（无需游戏内选人），你操控【1P】，AI 自动接管【2P 对手席】。",
        "guide_2v2": "• 自动接管：你操控【1P】，AI 自动接管【2P 作为你的队友】，共同挑战 2 名最高难度电脑。",
        "guide_1v3_h": "• 自动接管：开局由你亲自操控【1P】一打三；危机时刻随时按【F11】即可让 AI 瞬间接管 1P 救场！",
        "guide_1v3_a": "• 自动接管：AI 自动接管【1P】独战 3 名最高难度电脑；随时按【F11】可切换由你接管 1P！",
        "guide_ai": "• 自动接管：AI 自动同时接管【1P 与 2P】展开巅峰内战；随时按【F11】可接管 1P 亲自下场！",
        "guide_badge": "• 画面版本徽章：战斗画面中，由 AI 接管的角色血条上方会自动显示像素版本号徽章【{badge}】（未标徽章的即真人玩家或游戏原版电脑，方便实战分辨与录屏直播）。",
        "guide_hotkey": "• 随时控制：F11 暂停/恢复 AI 接管 · F5 0.3秒重开 · F9 随机换对手与场地 · F10 隐藏/显示底部文字。",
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
        "status_rom_yellow": "已加载其它版本 ROM（黄灯兼容放行，已记住；如遇菜单异常可勾选「改版手动进局」）",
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
        "bs_err_failed": "自动生成开战缓存失败（{st}）。\n若您使用的是特殊改版 ROM，请勾选主界面第 3 栏的「改版手动进局」后再开战！",
    },
    "en": {
        "win_title": "Yu Yu Hakusho: Makyou Toitsusen — Live AI Launcher",
        "hdr_title": "Yu Yu Hakusho: Makyou Toitsusen — Live AI",
        "hdr_sub": "1994 SEGA MD 4P Fighter  ·  Pure CPU 60fps Stereo",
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
        "bar_hotkeys": "F5 Rematch  |  F9 Random  |  F10 OSD  |  F11 Toggle AI",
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
        "preset_pragmatic_title": "Pragmatic Grandmaster",
        "preset_pragmatic_desc": "Pure win-rate optimization with ruthless defense, anti-loop pressure, and peak match strength.",
        "preset_agile_title": "Agile Style Master (Recommended)",
        "preset_agile_desc": "Expressive combos & specials with 4 selectable fighting personas in 1v1 — closest to human pros.",
        "preset_sparring_title": "Sparring Partner",
        "preset_sparring_desc": "Solid fundamentals with humane breathing room — great for warming up and combo practice.",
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
        "chk_sound": "Audio",
        "chk_replay": "Auto-Replay",
        "chk_compat": "Manual Entry",
        "right1_title": "AI Auto-Takeover & HUD Badge Guide",
        "right2_title": "Active Controls (Keyboard & Xbox/PS Gamepad Ready)",
        "guide_1v1": "• Auto-Takeover: Skips menus into battle in 0.3s. You control [1P] and AI takes over [2P].",
        "guide_2v2": "• Auto-Takeover: You control [1P] and AI fights as your [2P Teammate] vs two Super CPUs.",
        "guide_1v3_h": "• Auto-Takeover: You start 1v3 as [1P]. Press [F11] anytime for instant AI takeover rescue!",
        "guide_1v3_a": "• Auto-Takeover: AI solos 3 Super CPUs as [1P]. Press [F11] anytime to jump in as 1P!",
        "guide_ai": "• Auto-Takeover: AI controls both [1P & 2P] in a 60fps exhibition. Press [F11] to take over 1P!",
        "guide_badge": "• HUD Version Badge: Every AI-controlled fighter shows a pixel badge [{badge}] above their HP bar (unbadged = Human or 1994 ROM CPU).",
        "guide_hotkey": "• Live Hotkeys: F11 Toggle AI · F5 0.3s Rematch · F9 Random Foes/Stage · F10 Toggle Bottom OSD.",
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
        "status_rom_yellow": "Loaded compatible ROM (Yellow tier; enable [Manual Entry] if intro menus differ).",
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
        "bs_err_failed": "Auto-generating instant-entry cache failed ({st}).\nIf using a ROM hack, check [Manual Entry] in section 3 before starting!",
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


def format_replay_localized(item: dict[str, Any], lang: str) -> tuple[str, str, str, str]:
    """Return localized (mode_str, matchup_str, stage_str, result_str) for any .yyhrep.gz entry."""
    mode = str(item.get("mode", "1v1"))
    mode_s = tr(lang, "rep_mode_ai") if mode == "ai_vs_ai" else mode

    # Dynamic matchup formatting from saved slots so replays render cleanly in any UI language!
    slots = item.get("slots")
    if isinstance(slots, list) and len(slots) >= 4 and any(slots):
        nm = lambda idx: (_rom_idx_en_name(idx) if lang == "en" else _rom_idx_cn_name(idx))
        i0, i1, i2, i3 = int(slots[0]), int(slots[1]), int(slots[2]), int(slots[3])
        if mode in ("1v1", "ai_vs_ai"):
            matchup_s = f"{nm(i0)} vs {nm(i3)}"
        elif mode == "2v2":
            matchup_s = f"{nm(i0)}+{nm(i3)} vs {nm(i1)}+{nm(i2)}"
        else:
            matchup_s = f"{nm(i0)} vs {nm(i1)}/{nm(i2)}/{nm(i3)}"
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
    duel_hud_tag: str | None = None
    onnx_rel: str | None = None
    duel_onnx_rel: str | None = None
    supports_styles: bool = False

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
        if self.onnx_rel:
            op = ROOT / self.onnx_rel
            if op.exists():
                return op, self.hud_tag
        return ROOT / self.ckpt_rel, self.hud_tag


PRESETS: tuple[DifficultyPreset, ...] = (
    DifficultyPreset(
        key="pragmatic",
        title="最强功利派",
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
        title="顶级灵活派（推荐）",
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
        title="进阶陪练",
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

    # Also auto-clear any remaining BizHawk single-key hotkey that collides with player's custom P1 keys
    for hk_name, hk_val in list(hk.items()):
        if hk_val and hk_val.strip() in p1_kb_used:
            hk[hk_name] = ""

    # Set non-overlapping P2 fallback bindings (only keep keyboard tokens that don't collide with P1)
    p2_defaults = {
        "P2 Up": ("I", "X2 DpadUp", "X2 LStickUp"),
        "P2 Down": ("K", "X2 DpadDown", "X2 LStickDown"),
        "P2 Left": ("J", "X2 DpadLeft", "X2 LStickLeft"),
        "P2 Right": ("L", "X2 DpadRight", "X2 LStickRight"),
        "P2 A": ("Space", "X2 X"),
        "P2 B": ("Backspace", "X2 A"),
        "P2 Start": ("RShift", "X2 Start"),
    }
    for biz_key, toks in p2_defaults.items():
        clean = [t for t in toks if _is_gamepad_or_mouse_token(t) or (t not in p1_kb_used)]
        gp[biz_key] = ", ".join(clean)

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
    """Derive short crisp 3-4 char arcade HUD version tag (e.g. V3.3, V4.3, V6.4)."""
    name = ckpt_path.stem.lower()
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
    record_replay: bool = False,
    replay_mode: bool = False,
    replay_file: str = "",
    replay_verify_out: str = "",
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
        f"  record_replay = {'true' if record_replay else 'false'},",
        f"  replay_mode = {'true' if replay_mode else 'false'},",
        f'  replay_file = "{replay_file}",',
        f'  replay_verify_out = "{replay_verify_out}",',
        "}",
    ]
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
    """Captures 60Hz frame-exact (p1_pad, p2_pad) inputs + 15Hz AI decision trace into ~20KB .yyhrep.gz."""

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
        self.mode = "1v1"
        self.slots: list[int] = [0, 0, 0, 0]
        self.stage: int = 0
        self.ai_p1_init = False
        self.ai_p2_init = False
        self.started_ts = ""
        self.frames = array("H")  # alternating uint16: p1_f0, p2_f0, p1_f1, p2_f1, ...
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
    ) -> None:
        self.active = True
        self.mode = str(mode)
        self.slots = [int(x) for x in (slots[:4] + [0, 0, 0, 0])[:4]]
        self.stage = int(stage)
        self.ai_p1_init = bool(ai_p1)
        self.ai_p2_init = bool(ai_p2)
        self.started_ts = time.strftime("%Y-%m-%d %H:%M:%S")
        self.frames = array("H")
        self.decisions = []
        self.last_fighters_raw = []

    def append_frames(self, rec_list: list[int] | None) -> None:
        if not self.active or not rec_list:
            return
        n = (len(rec_list) // 2) * 2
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
        frame_idx = len(self.frames) // 2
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
        for row in end_fighters:
            # raw Lua fighter tuple: [slot, char_id, team, hp, sp, x, y, vx, vy, facing, pose, motion, ...]
            slot, _cid, team, hp, sp, x, y = int(row[0]), int(row[1]), int(row[2]), int(row[3]), int(row[4]), int(row[5]), int(row[6])
            mot = int(row[11]) if len(row) > 11 else 0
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
                res = "1P胜" if win_t == 1 else "2P胜"
            else:
                res = "我方胜" if win_t == 1 else "敌方胜"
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
        total_frames = len(self.frames) // 2
        if total_frames < self.min_frames:
            return None

        ef = end_fighters if end_fighters else self.last_fighters_raw
        result_str, end_hps, digest = self._infer_result(ef)

        i0, i1, i2, i3 = self.slots
        if self.mode in ("1v1", "ai_vs_ai"):
            matchup_cn = f"{_rom_idx_cn_name(i0)} vs {_rom_idx_cn_name(i3)}"
            slug = f"{_rom_idx_en_slug(i0)}_vs_{_rom_idx_en_slug(i3)}"
        elif self.mode == "2v2":
            matchup_cn = f"{_rom_idx_cn_name(i0)}+{_rom_idx_cn_name(i3)} vs {_rom_idx_cn_name(i1)}+{_rom_idx_cn_name(i2)}"
            slug = f"{_rom_idx_en_slug(i0)}_{_rom_idx_en_slug(i3)}_2v2"
        else:
            matchup_cn = f"{_rom_idx_cn_name(i0)} vs {_rom_idx_cn_name(i1)}/{_rom_idx_cn_name(i2)}/{_rom_idx_cn_name(i3)}"
            slug = f"{_rom_idx_en_slug(i0)}_1v3"

        # Guarantee little-endian bytes for cross-platform safety
        arr = array("H", self.frames)
        if sys.byteorder != "little":
            arr.byteswap()
        frames_b64 = base64.b64encode(arr.tobytes()).decode("ascii")

        payload = {
            "format": "yyh-replay-v1",
            "created_at": self.started_ts or time.strftime("%Y-%m-%d %H:%M:%S"),
            "mode": self.mode,
            "preset": self.preset_key,
            "ai_badge": self.ai_badge,
            "model_name": self.model_name,
            "model_sha8": self.model_sha8,
            "rom_crc32": self.rom_crc32,
            "rom_name": self.rom_name,
            "slots": self.slots,
            "stage": self.stage,
            "stage_name": STAGE_ID_TO_NAME.get(self.stage, f"场地#{self.stage}"),
            "matchup_cn": matchup_cn,
            "ai_p1_init": self.ai_p1_init,
            "ai_p2_init": self.ai_p2_init,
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

        REPLAYS_DIR.mkdir(parents=True, exist_ok=True)
        ts_tag = time.strftime("%Y%m%d_%H%M%S")
        res_tag = {"1P胜": "P1WIN", "2P胜": "P2WIN", "我方胜": "WIN", "敌方胜": "LOSE", "平局": "DRAW"}.get(result_str, "PARTIAL")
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
                    "mode": d.get("mode", "1v1"),
                    "slots": d.get("slots", [0, 0, 0, 0]),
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
    verify_out: Path | None = None,
    chromeless: bool = False,
) -> subprocess.Popen[bytes]:
    """Launch BizHawk in pure 60fps bit-exact Replay Player mode (zero PyTorch/AI load, instant start!)."""
    data = load_replay_data(replay_path)
    mode = str(data.get("mode", "1v1"))
    slots = [int(x) for x in data.get("slots", [0, 0, 0, 0])]
    s0, s1, s2, s3 = (slots + [0, 0, 0, 0])[:4]
    stage = int(data.get("stage", 0))
    raw_frames = base64.b64decode(data["frames_b64"])

    # Stage binary frames, ROM, Lua, and builder savestate to pure-ASCII temp paths
    bin_path = Path(tempfile.gettempdir()) / "yyh_replay_inputs.bin"
    bin_path.write_bytes(raw_frames)
    ascii_rom = stage_ascii_rom(rom_path, rom_crc32 or "replay")
    ascii_lua = stage_ascii_lua()
    build_state_s = stage_builder_savestate(mode, rom_path=rom_path, rom_crc32=rom_crc32 or "replay")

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
        record_replay=False,
        replay_mode=True,
        replay_file=str(bin_path).replace("\\", "/"),
        replay_verify_out=verify_str,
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
        airborne = bool(flags & 0x08) and not lane_trans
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
        seed: int = 42,
    ) -> None:
        self.model = model
        self.is_onnx = hasattr(model, "step_duel") and hasattr(model, "step_v5_crowd")
        if self.is_onnx:
            self.is_v5_crowd = bool(model.is_v5_crowd)
            self.is_crowd = False
            self.num_styles = int(model.num_styles)
        else:
            self.is_v5_crowd = (StandaloneCrowdNetV5 is not None) and isinstance(model, StandaloneCrowdNetV5)
            self.is_crowd = (CrowdNetV4 is not None) and isinstance(model, CrowdNetV4)
            self.num_styles = int(getattr(model, "num_styles", 0)) if not (self.is_crowd or self.is_v5_crowd) else 0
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
        self.prev_own_lane: bool | None = None
        self.prev_action = 0
        self.prev_primary_slot = -1
        self.prev_foe_hps: dict[int, int] = {}
        self.prev_all_hp_sum: int | None = None
        self.mutual_nodmg_frames = 0
        self.recent_actions: deque[int] = deque(maxlen=16)
        self.last_char_id = -1
        self.last_action_text = ""
        self.last_top3: list[list[Any]] = []
        self.decisions = 0
        self.skills_cast = 0
        self.supers_cast = 0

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
        self.initialized = False
        self.round_frame = 0
        self.last_offense_frame = 0
        self.empty_bounces = 0
        self.last_lane_switch = -9999
        self.throws_used = 0
        self.last_throw_frame = -9999
        self.prev_own_lane = None
        self.prev_action = 0
        self.prev_primary_slot = -1
        self.prev_foe_hps.clear()
        self.prev_all_hp_sum = None
        self.mutual_nodmg_frames = 0
        self.recent_actions.clear()
        self.last_char_id = -1
        self.last_action_text = ""
        self.last_top3 = []
        self.pick_style(avoid=avoid_style)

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
            if (self.round_frame - self.last_lane_switch) <= 180 and (self.round_frame - self.last_offense_frame) > 60:
                self.empty_bounces = min(5, self.empty_bounces + 1)
            self.last_lane_switch = self.round_frame
        self.prev_own_lane = own_lane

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

        if self.is_v5_crowd:
            if (own[11], own[10]) == THROW_SIGNATURE and (self.round_frame - self.last_throw_frame) > 45:
                self.throws_used += 1
                self.last_throw_frame = self.round_frame

        mask_np = encode_frame(
            pair_f,
            pair_o,
            seat,
            frame=self.round_frame,
            round_limit=round_limit,
            idle_frames=idle_now,
            empty_bounces=self.empty_bounces,
            throws_used=(self.throws_used if self.is_v5_crowd else 0),
            prev_action=self.prev_action,
            out_scalars=self._tmp_frame,
            out_cats=self.cats,
            out_obj_cats=self.obj_cats,
        )

        first_step = not self.initialized
        if first_step:
            self.stack[:, :] = self._tmp_frame[None, :]
            self.initialized = True
            self.last_char_id = own[1]
        else:
            self.stack[:-1, :] = self.stack[1:, :]
            self.stack[-1, :] = self._tmp_frame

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
            if self.num_styles > 0 and self.active_style < 0:
                self.pick_style()
            if self.is_onnx:
                logits_np, self.onnx_hidden = self.model.step_duel(
                    sc_np, ca_np, oc_np, mk_np, self.onnx_hidden, style_id=self.active_style,
                )
            else:
                if self.num_styles > 0 and self._style_tensor is None:
                    self.pick_style()
                logits_t, _, self.base_hidden = self.model.step(
                    torch.from_numpy(sc_np), torch.from_numpy(ca_np), torch.from_numpy(oc_np), torch.from_numpy(mk_np),
                    self.base_hidden, act_only=True, style_id=self._style_tensor,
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

            pads, skill_name, is_super = action_pads(own[1], own[9], act, motion=own[11])
            self.pad_queue.extend(pads)
            self.prev_action = act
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
        compat_manual: bool = False,
        preset_key: str = "",
        record_replay: bool = True,
        min_replay_frames: int = 180,
        chromeless: bool = False,
        test_frames: int = 0,
        lang: str = "zh",
        on_status: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.mode = mode
        self.ckpt_path = ckpt_path
        self.temperature = temperature
        self.human_pause = human_pause
        self.hud_tag = hud_tag
        self.rom_path = Path(rom_path) if rom_path is not None else ROM_PATH
        self.rom_crc32 = rom_crc32 or "default"
        self.style_id = int(style_id)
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
        self.compat_manual = bool(compat_manual)
        self.preset_key = preset_key
        self.record_replay = bool(record_replay)
        self.min_replay_frames = max(1, int(min_replay_frames))
        self.chromeless = chromeless
        self.test_frames = test_frames
        self.lang = lang if lang in I18N else "zh"
        self.on_status = on_status

        self._stop_evt = threading.Event()
        self._thread: threading.Thread | None = None
        self._proc: subprocess.Popen[bytes] | None = None
        self._server: socket.socket | None = None
        self._conn: socket.socket | None = None
        self.saved_replays: list[str] = []
        self.summary: dict[str, Any] = {}
        self.error: str | None = None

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

            # Configure BizHawk 6-button INI & Lua session cfg (with custom keyboard & gamepad mappings!)
            cfg_path = build_play_config(
                key_scheme=self.key_scheme,
                custom_kb=self.custom_kb,
                custom_pad=self.custom_pad,
                zoom=self.zoom,
                sound_on=self.sound_on,
                preserve_user_gamepad=True,
            )

            ai_p1 = (self.mode == "1v3" and not self.human_1v3_start) or (self.mode == "ai_vs_ai")
            ai_p2 = self.mode in ("1v1", "2v2", "ai_vs_ai")
            toggle_port = 1 if self.mode in ("1v3", "ai_vs_ai") else 2

            s0 = char_spec_to_rom_idx(self.p1_char)
            if self.mode in ("1v1", "ai_vs_ai"):
                s1, s2, s3 = 0, 0, char_spec_to_rom_idx(self.ai_char)
            elif self.mode == "2v2":
                s1 = char_spec_to_rom_idx(self.cp1_char)
                s2 = char_spec_to_rom_idx(self.cp2_char)
                s3 = char_spec_to_rom_idx(self.ai_char)
            else:  # 1v3
                s1 = char_spec_to_rom_idx(self.cp1_char)
                s2 = char_spec_to_rom_idx(self.cp2_char)
                s3 = char_spec_to_rom_idx(self.cp3_char)
            stage_val = stage_spec_to_rom_val(self.stage)
            build_state_s = "" if self.compat_manual else stage_builder_savestate(
                self.mode, rom_path=self.rom_path, rom_crc32=self.rom_crc32, on_status=self._emit, lang=self.lang,
            )

            LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            log_fh = LOG_PATH.open("w", encoding="utf-8")

            def plog(line: str) -> None:
                try:
                    log_fh.write(f"[{time.strftime('%H:%M:%S')}] {line}\n")
                    log_fh.flush()
                except Exception:
                    pass

            plog(
                f"session start mode={self.mode} ckpt={self.ckpt_path.name} kind={model_kind} "
                f"rom={self.rom_path.name} crc={self.rom_crc32} compat={self.compat_manual} "
                f"T={self.temperature} pause={self.human_pause} slots=({s0},{s1},{s2},{s3}) stage={stage_val}"
            )

            ai_badge = infer_ai_badge(self.ckpt_path, self.mode)
            enable_replay = self.record_replay and (not self.compat_manual)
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
                record_replay=enable_replay,
            )

            # Pure-ASCII temp staging so Chinese install directories never break BizHawk/Lua
            ascii_rom = stage_ascii_rom(self.rom_path, self.rom_crc32)
            ascii_lua = stage_ascii_lua()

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

            agent_p1 = LiveAIAgent(
                model,
                target_slot=0,
                temperature=self.temperature,
                human_pause=self.human_pause,
                style_id=self.style_id,
                seed=int(time.time() * 1000) & 0x7FFFFFFF,
            )
            agent_p2 = LiveAIAgent(
                model,
                target_slot=3,
                temperature=self.temperature,
                human_pause=self.human_pause,
                style_id=self.style_id,
                seed=(int(time.time() * 1000) + 1337) & 0x7FFFFFFF,
            )
            agent_p1.pick_style()
            agent_p2.pick_style(avoid=agent_p1.active_style if (self.mode == "ai_vs_ai" and self.style_id < 0) else None)

            recorder = MatchReplayRecorder(
                preset_key=self.preset_key,
                ai_badge=ai_badge,
                model_name=self.ckpt_path.name,
                model_sha8=_file_sha256_prefix(self.ckpt_path),
                rom_crc32=self.rom_crc32,
                rom_name=self.rom_path.name,
                min_frames=self.min_replay_frames,
            )

            def _finalize_replay(end_fighters_raw: list[list[int]] | None, reason: str) -> Path | None:
                if not recorder.active:
                    return None
                saved = recorder.finish_and_save(
                    end_fighters=end_fighters_raw,
                    reason=reason,
                    p1_style=agent_p1.active_style_tag,
                    p2_style=agent_p2.active_style_tag,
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
                        recorder.start_match(
                            mode=str(msg.get("mode", self.mode)),
                            slots=list(msg.get("slots", [0, 0, 0, 0])),
                            stage=int(msg.get("stage", 0)),
                            ai_p1=bool(msg.get("ai_p1", ai_p1)),
                            ai_p2=bool(msg.get("ai_p2", ai_p2)),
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

                    p1_pads = [0, 0, 0, 0]
                    p2_pads = [0, 0, 0, 0]
                    p1_act: int | None = None
                    p1_top3: list[list[Any]] | None = None
                    p2_act: int | None = None
                    p2_top3: list[list[Any]] | None = None
                    act_tags: list[str] = []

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
                            "decisions": agent_p1.decisions + agent_p2.decisions,
                            "skills": agent_p1.skills_cast + agent_p2.skills_cast,
                            "supers": agent_p1.supers_cast + agent_p2.supers_cast,
                        })

            _finalize_replay(None, "closed")

            self.summary = {
                "mode": self.mode,
                "model": self.ckpt_path.name,
                "model_kind": model_kind,
                "p1_style": agent_p1.active_style_tag or None,
                "p2_style": agent_p2.active_style_tag or None,
                "load_ms": round(load_ms, 1),
                "decisions_p1": agent_p1.decisions,
                "decisions_p2": agent_p2.decisions,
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
            _console("[Session] Emulator closed, returning to launcher.")
            if self.saved_replays:
                self._emit({
                    "state": "stopped",
                    "text": tr(self.lang, "sess_stopped_saved", n=len(self.saved_replays)),
                })
            else:
                self._emit({"state": "stopped", "text": tr(self.lang, "sess_stopped")})


# ---- Polished Native Dark Tkinter Launcher GUI -----------------------------
def run_gui(*, default_lang: str | None = None, force_lang: str | None = None) -> None:
    import ctypes
    import tkinter as tk
    from tkinter import filedialog, font as tkfont, messagebox, ttk

    # Crisp DPI scaling on Windows 10/11 high-DPI monitors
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

    mutex_handle = _acquire_single_instance_mutex()
    if mutex_handle is False:
        r_tmp = tk.Tk()
        r_tmp.withdraw()
        messagebox.showinfo(tr(init_lang, "info_already_running_title"), tr(init_lang, "info_already_running_msg"))
        r_tmp.destroy()
        return

    root = tk.Tk()
    root.title(tr(init_lang, "win_title"))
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
    raw_saved_pad = settings.get("custom_pad") if isinstance(settings.get("custom_pad"), dict) else {}
    custom_pad_state: dict[str, list[str]] = {
        k: (list(raw_saved_pad[k]) if isinstance(raw_saved_pad.get(k), list) and raw_saved_pad[k] else list(v))
        for k, v in PAD_PRESET_DEFAULT.items()
    }
    idle_status: dict[str, Any] = {"key": "status_ready_no_rom", "kw": {}, "fg": ACCENT_HI}

    def set_idle_status(key: str, fg_color: str, **kw: Any) -> None:
        idle_status["key"] = key
        idle_status["kw"] = kw
        idle_status["fg"] = fg_color
        status_var.set(L(key, **kw))
        lbl_status.configure(fg=fg_color)

    def persist_current_settings() -> None:
        info = rom_state.get("info")
        sel_style_id = style_label_to_id.get(style_var.get(), -1)
        data = {
            "lang": lang_var.get(),
            "rom_path": info["path"] if info else "",
            "mode": mode_var.get(),
            "preset": preset_var.get(),
            "style_id": int(sel_style_id),
            "style": style_var.get(),
            "key_scheme": key_scheme_var.get(),
            "custom_kb": dict(custom_kb_state),
            "custom_pad": {k: list(v) for k, v in custom_pad_state.items()},
            "zoom": int(zoom_var.get()),
            "sound_on": bool(sound_var.get()),
            "compat_manual": bool(compat_manual_var.get()),
            "record_replay": bool(record_replay_var.get()),
        }
        save_user_settings(data)

    # 1. Header Bar (Title left, Subtitle + Live Language Switcher Pill right)
    hdr = tk.Frame(root, bg=HDR_BG, pady=10, padx=16)
    hdr.pack(fill="x", side="top")
    hdr_title_lbl = tk.Label(hdr, text=L("hdr_title"), font=FONT_TITLE, bg=HDR_BG, fg=FG)
    hdr_title_lbl.pack(side="left")

    lang_pill = tk.Frame(hdr, bg=CARD2, highlightbackground=BORDER, highlightthickness=1)
    lang_pill.pack(side="right", padx=(12, 0), pady=2)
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
    body.columnconfigure(0, weight=11)
    body.columnconfigure(1, weight=9)
    body.rowconfigure(0, weight=1)

    left = tk.Frame(body, bg=BG)
    left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
    right = tk.Frame(body, bg=BG)
    right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

    # --- Left Card 1: Battle Mode ---
    card_mode = tk.Frame(left, bg=CARD, padx=12, pady=9, highlightbackground=BORDER, highlightthickness=1)
    card_mode.pack(fill="x", pady=(0, 8))
    lbl_card1 = tk.Label(card_mode, text=L("card1_title"), font=FONT_H2, bg=CARD, fg=ACCENT_HI)
    lbl_card1.pack(anchor="w", pady=(0, 4))

    init_mode = settings.get("mode", "1v1")
    if init_mode not in ("1v1", "2v2", "1v3", "ai_vs_ai"):
        init_mode = "1v1"
    mode_var = tk.StringVar(value=init_mode)
    mode_desc_var = tk.StringVar(value=L(f"mode_{init_mode}_desc"))
    human_1v3_var = tk.BooleanVar(value=False)

    mode_rbs: dict[str, tk.Radiobutton] = {}
    for mkey, _mtitle, _ in MODES:
        rb = tk.Radiobutton(
            card_mode,
            text=L(f"mode_{mkey}_title"),
            variable=mode_var,
            value=mkey,
            font=FONT_BODY,
            bg=CARD,
            fg=FG,
            selectcolor=CARD2,
            activebackground=CARD,
            activeforeground=FG,
            anchor="w",
            cursor="hand2",
        )
        rb.pack(fill="x", pady=1)
        mode_rbs[mkey] = rb

    def _bind_auto_wrap(container: tk.Widget, label: tk.Label, pad: int = 28) -> None:
        def _on_cfg(ev) -> None:
            if ev.widget is not container:
                return
            w = max(260, int(ev.width) - pad)
            if abs(int(label.cget("wraplength") or 0) - w) > 8:
                label.configure(wraplength=w)
        container.bind("<Configure>", _on_cfg, add="+")

    lbl_mode_desc = tk.Label(card_mode, textvariable=mode_desc_var, font=FONT_SMALL, bg=CARD, fg=MUTED, wraplength=600, justify="left", anchor="w")
    lbl_mode_desc.pack(fill="x", anchor="w", pady=(3, 1))
    _bind_auto_wrap(card_mode, lbl_mode_desc, pad=26)

    chk_1v3_human = tk.Checkbutton(
        card_mode,
        text=L("chk_1v3_human"),
        variable=human_1v3_var,
        font=FONT_SMALL,
        bg=CARD,
        fg=GOLD,
        selectcolor=CARD2,
        activebackground=CARD,
        activeforeground=GOLD,
        cursor="hand2",
    )

    # --- Left Card 2: AI Difficulty (Clean 3 Tiers, Zero Debug Clutter!) ---
    card_ai = tk.Frame(left, bg=CARD, padx=12, pady=9, highlightbackground=BORDER, highlightthickness=1)
    card_ai.pack(fill="x", pady=(0, 8))
    lbl_card2 = tk.Label(card_ai, text=L("card2_title"), font=FONT_H2, bg=CARD, fg=ACCENT_HI)
    lbl_card2.pack(anchor="w", pady=(0, 4))

    init_preset = settings.get("preset", "agile")
    init_preset = PRESET_ALIASES.get(init_preset, init_preset)
    if init_preset not in PRESET_MAP:
        init_preset = "agile"
    preset_var = tk.StringVar(value=init_preset)
    preset_desc_var = tk.StringVar(value=L(f"preset_{init_preset}_desc"))

    preset_rbs: dict[str, tk.Radiobutton] = {}
    for p in PRESETS:
        rb = tk.Radiobutton(
            card_ai,
            text=L(f"preset_{p.key}_title"),
            variable=preset_var,
            value=p.key,
            font=FONT_BODY,
            bg=CARD,
            fg=FG,
            selectcolor=CARD2,
            activebackground=CARD,
            activeforeground=FG,
            anchor="w",
            cursor="hand2",
        )
        rb.pack(fill="x", pady=1)
        preset_rbs[p.key] = rb

    # Resolve saved style_id across both legacy ZH string and modern integer style_id
    all_style_label_to_id: dict[str, int] = {
        **{label: sid for sid, label, _ in STYLE_INFO},
        **{label: sid for sid, label, _ in STYLE_INFO_EN},
    }
    raw_sid = settings.get("style_id")
    if isinstance(raw_sid, int) and raw_sid in (-1, 0, 1, 2, 3):
        init_style_id = raw_sid
    else:
        init_style_id = all_style_label_to_id.get(str(settings.get("style", "")), -1)

    init_styles = get_style_list(init_lang)
    style_label_to_id: dict[str, int] = {label: sid for sid, label, _ in init_styles}
    style_choices = [label for _, label, _ in init_styles]
    init_style_lbl = next((label for sid, label, _ in init_styles if sid == init_style_id), style_choices[0])
    style_var = tk.StringVar(value=init_style_lbl)
    style_row = tk.Frame(card_ai, bg=CARD)
    lbl_style = tk.Label(style_row, text=L("lbl_style"), font=FONT_BODY, bg=CARD, fg=GOLD, width=11, anchor="w")
    lbl_style.pack(side="left")
    cb_style = ttk.Combobox(style_row, textvariable=style_var, values=style_choices, state="readonly", width=34, font=FONT_SMALL, style="Dark.TCombobox")
    cb_style.pack(side="left", fill="x", expand=True)

    lbl_preset_desc = tk.Label(card_ai, textvariable=preset_desc_var, font=FONT_SMALL, bg=CARD, fg=MUTED, wraplength=600, justify="left", anchor="w")
    lbl_preset_desc.pack(fill="x", anchor="w", pady=(4, 0))
    _bind_auto_wrap(card_ai, lbl_preset_desc, pad=26)

    # --- Left Card 3: Roster, Stage & Controls (Fixed Dark Dropdowns + Custom Keyboard & Gamepad!) ---
    card_opt = tk.Frame(left, bg=CARD, padx=12, pady=9, highlightbackground=BORDER, highlightthickness=1)
    card_opt.pack(fill="x")
    lbl_card3 = tk.Label(card_opt, text=L("card3_title"), font=FONT_H2, bg=CARD, fg=ACCENT_HI)
    lbl_card3.pack(anchor="w", pady=(0, 5))

    def _build_char_map(lang_code: str) -> dict[str, str]:
        return {tr(lang_code, "random_char"): "random", **{get_char_name(cid, lang_code): str(cid) for cid in CHAR_IDS}}

    def _build_stage_map(lang_code: str) -> dict[str, str]:
        return {name: ("random" if sid < 0 else str(sid)) for sid, name in get_stage_list(lang_code)}

    char_label_to_id: dict[str, str] = _build_char_map(init_lang)
    char_choices = list(char_label_to_id.keys())
    stage_label_to_id: dict[str, str] = _build_stage_map(init_lang)
    stage_choices = list(stage_label_to_id.keys())

    slot_a_var = tk.StringVar(value=char_choices[0])
    slot_b_var = tk.StringVar(value=char_choices[0])
    slot_c_var = tk.StringVar(value=char_choices[0])
    slot_d_var = tk.StringVar(value=char_choices[0])
    stage_var = tk.StringVar(value=stage_choices[0])

    r_f1 = tk.Frame(card_opt, bg=CARD)
    r_f1.pack(fill="x", pady=2)
    lbl_a = tk.Label(r_f1, text=L("slot_p1_you"), font=FONT_BODY, bg=CARD, fg=ACCENT_HI, width=11, anchor="w")
    lbl_a.pack(side="left")
    cb_a = ttk.Combobox(r_f1, textvariable=slot_a_var, values=char_choices, state="readonly", width=15, font=FONT_SMALL, style="Dark.TCombobox")
    cb_a.pack(side="left", fill="x", expand=True, padx=(0, 10))
    lbl_b = tk.Label(r_f1, text=L("slot_p2_ai"), font=FONT_BODY, bg=CARD, fg=GOLD, width=11, anchor="w")
    lbl_b.pack(side="left")
    cb_b = ttk.Combobox(r_f1, textvariable=slot_b_var, values=char_choices, state="readonly", width=15, font=FONT_SMALL, style="Dark.TCombobox")
    cb_b.pack(side="left", fill="x", expand=True)

    r_f2 = tk.Frame(card_opt, bg=CARD)
    lbl_c = tk.Label(r_f2, text=L("slot_cp1"), font=FONT_BODY, bg=CARD, fg=FG, width=11, anchor="w")
    lbl_c.pack(side="left")
    cb_c = ttk.Combobox(r_f2, textvariable=slot_c_var, values=char_choices, state="readonly", width=15, font=FONT_SMALL, style="Dark.TCombobox")
    cb_c.pack(side="left", fill="x", expand=True, padx=(0, 10))
    lbl_d = tk.Label(r_f2, text=L("slot_cp2"), font=FONT_BODY, bg=CARD, fg=FG, width=11, anchor="w")
    lbl_d.pack(side="left")
    cb_d = ttk.Combobox(r_f2, textvariable=slot_d_var, values=char_choices, state="readonly", width=15, font=FONT_SMALL, style="Dark.TCombobox")
    cb_d.pack(side="left", fill="x", expand=True)

    r_stage = tk.Frame(card_opt, bg=CARD)
    r_stage.pack(fill="x", pady=2)
    lbl_stage = tk.Label(r_stage, text=L("lbl_stage"), font=FONT_BODY, bg=CARD, fg=FG, width=11, anchor="w")
    lbl_stage.pack(side="left")
    cb_stage = ttk.Combobox(r_stage, textvariable=stage_var, values=stage_choices, state="readonly", width=26, font=FONT_SMALL, style="Dark.TCombobox")
    cb_stage.pack(side="left", fill="x", expand=True)

    # Clear selection highlight after picking any dropdown item so text stays crisp
    for _cb in (cb_style, cb_a, cb_b, cb_c, cb_d, cb_stage):
        _cb.bind("<<ComboboxSelected>>", lambda e: e.widget.selection_clear())

    init_scheme = settings.get("key_scheme", "wasd")
    if init_scheme not in ("wasd", "arrows", "custom"):
        init_scheme = "wasd"
    key_scheme_var = tk.StringVar(value=init_scheme)

    r2 = tk.Frame(card_opt, bg=CARD)
    r2.pack(fill="x", pady=(4, 2))
    lbl_scheme = tk.Label(r2, text=L("lbl_scheme"), font=FONT_BODY, bg=CARD, fg=FG, width=11, anchor="w")
    lbl_scheme.pack(side="left")
    rb_wasd = tk.Radiobutton(r2, text=L("scheme_wasd"), variable=key_scheme_var, value="wasd", font=FONT_SMALL, bg=CARD, fg=FG, selectcolor=CARD2, activebackground=CARD, activeforeground=FG, cursor="hand2")
    rb_wasd.pack(side="left", padx=(0, 6))
    rb_arrows = tk.Radiobutton(r2, text=L("scheme_arrows"), variable=key_scheme_var, value="arrows", font=FONT_SMALL, bg=CARD, fg=FG, selectcolor=CARD2, activebackground=CARD, activeforeground=FG, cursor="hand2")
    rb_arrows.pack(side="left", padx=(0, 6))
    rb_custom = tk.Radiobutton(r2, text=L("scheme_custom"), variable=key_scheme_var, value="custom", font=FONT_SMALL, bg=CARD, fg=GOLD, selectcolor=CARD2, activebackground=CARD, activeforeground=GOLD, cursor="hand2")
    rb_custom.pack(side="left")

    r2_btns = tk.Frame(card_opt, bg=CARD)
    r2_btns.pack(fill="x", pady=(2, 3))
    lbl_btns_pad = tk.Label(r2_btns, text="", bg=CARD, width=10)
    lbl_btns_pad.pack(side="left")
    btn_kb_cfg = tk.Button(
        r2_btns,
        text=L("btn_kb_cfg"),
        font=FONT_SMALL,
        bg="#243452",
        fg=FG,
        activebackground=ACCENT,
        activeforeground="white",
        relief="flat",
        padx=10,
        pady=3,
        cursor="hand2",
    )
    btn_kb_cfg.pack(side="left", padx=(0, 8))
    btn_pad_cfg = tk.Button(
        r2_btns,
        text=L("btn_pad_cfg"),
        font=FONT_SMALL,
        bg="#243452",
        fg=GOLD,
        activebackground=ACCENT,
        activeforeground="white",
        relief="flat",
        padx=10,
        pady=3,
        cursor="hand2",
    )
    btn_pad_cfg.pack(side="left")

    zoom_var = tk.IntVar(value=int(settings.get("zoom", 3)))
    sound_var = tk.BooleanVar(value=bool(settings.get("sound_on", True)))
    compat_manual_var = tk.BooleanVar(value=bool(settings.get("compat_manual", False)))
    record_replay_var = tk.BooleanVar(value=bool(settings.get("record_replay", True)))
    r3 = tk.Frame(card_opt, bg=CARD)
    r3.pack(fill="x", pady=2)
    lbl_zoom = tk.Label(r3, text=L("lbl_zoom"), font=FONT_BODY, bg=CARD, fg=FG, width=10, anchor="w")
    lbl_zoom.pack(side="left")
    for z in (2, 3, 4):
        tk.Radiobutton(r3, text=f"{z}x", variable=zoom_var, value=z, font=FONT_SMALL, bg=CARD, fg=FG, selectcolor=CARD2, activebackground=CARD, activeforeground=FG, cursor="hand2").pack(side="left", padx=1)
    chk_sound = tk.Checkbutton(r3, text=L("chk_sound"), variable=sound_var, font=FONT_SMALL, bg=CARD, fg=FG, selectcolor=CARD2, activebackground=CARD, activeforeground=FG, cursor="hand2")
    chk_sound.pack(side="left", padx=(6, 2))
    chk_replay = tk.Checkbutton(r3, text=L("chk_replay"), variable=record_replay_var, font=FONT_SMALL, bg=CARD, fg=ACCENT_HI, selectcolor=CARD2, activebackground=CARD, activeforeground=ACCENT_HI, cursor="hand2")
    chk_replay.pack(side="left", padx=(1, 2))
    chk_compat = tk.Checkbutton(r3, text=L("chk_compat"), variable=compat_manual_var, font=FONT_SMALL, bg=CARD, fg=MUTED, selectcolor=CARD2, activebackground=CARD, activeforeground=FG, cursor="hand2")
    chk_compat.pack(side="left")

    # --- Right Card 1: Clear AI Auto-Takeover & Version Badge Explanation ---
    card_takeover = tk.Frame(right, bg=CARD, padx=12, pady=9, highlightbackground=BORDER, highlightthickness=1)
    card_takeover.pack(fill="x", pady=(0, 8))
    lbl_right1 = tk.Label(card_takeover, text=L("right1_title"), font=FONT_H2, bg=CARD, fg=GREEN)
    lbl_right1.pack(anchor="w", pady=(0, 4))

    takeover_txt = tk.Text(
        card_takeover,
        font=FONT_SMALL,
        bg=CARD2,
        fg=FG,
        relief="flat",
        borderwidth=0,
        highlightthickness=0,
        wrap="word" if init_lang == "en" else "char",
        height=8,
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
        m = mode_var.get()
        p = PRESET_MAP[preset_var.get()]
        _ckpt_p, badge = p.resolve_ckpt_and_tag(m)
        if m == "1v1":
            seat_txt = L("guide_1v1")
        elif m == "2v2":
            seat_txt = L("guide_2v2")
        elif m == "1v3":
            seat_txt = L("guide_1v3_h") if human_1v3_var.get() else L("guide_1v3_a")
        else:
            seat_txt = L("guide_ai")

        badge_txt = L("guide_badge", badge=badge)
        hotkey_txt = L("guide_hotkey")
        full_txt = f"{seat_txt}\n\n{badge_txt}\n\n{hotkey_txt}"
        takeover_txt.configure(state="normal")
        takeover_txt.delete("1.0", "end")
        takeover_txt.insert("1.0", full_txt)
        takeover_txt.configure(state="disabled")

    def refresh_keymap(*_) -> None:
        cur_lang = lang_var.get()
        kb = get_active_kb_map()
        sc_key = key_scheme_var.get()
        sc_name = L(f"km_scheme_{sc_key}") if sc_key in ("wasd", "arrows", "custom") else ""
        pa = format_pad_tokens(custom_pad_state.get("A", []), lang=cur_lang)
        pb = format_pad_tokens(custom_pad_state.get("B", []), lang=cur_lang)
        pc = format_pad_tokens(custom_pad_state.get("C", []), lang=cur_lang)
        px = format_pad_tokens(custom_pad_state.get("X", []), lang=cur_lang)
        py = format_pad_tokens(custom_pad_state.get("Y", []), lang=cur_lang)
        pz = format_pad_tokens(custom_pad_state.get("Z", []), lang=cur_lang)
        pst = format_pad_tokens(custom_pad_state.get("Start", []), lang=cur_lang)
        f_k = lambda k: format_kb_token(kb[k])
        hdr_line = L("km_header", scheme=sc_name)
        body_txt = L(
            "km_body",
            up=f_k("Up"),
            down=f_k("Down"),
            left=f_k("Left"),
            right=f_k("Right"),
            a=f_k("A"),
            b=f_k("B"),
            c=f_k("C"),
            xy=f"{f_k('X')} / {f_k('Y')}",
            zst=f"{f_k('Z')} / {f_k('Start')}",
            pa=pa,
            pb=pb,
            pc=pc,
            px=px,
            py=py,
            pz=pz,
            pst=pst,
        )
        keymap_lbl.configure(text=f"{hdr_line}\n{body_txt}")

    def open_kb_dialog() -> None:
        cur_lang = lang_var.get()
        dlg = tk.Toplevel(root)
        dlg.title(L("kb_title"))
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
            same_replay_group = (rep_crc == cur_crc) or any(
                (rep_crc in grp) and (cur_crc in grp) for grp in REPLAY_COMPAT_GROUPS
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

    btn_kb_cfg.configure(command=open_kb_dialog)
    btn_pad_cfg.configure(command=open_gamepad_dialog)
    btn_replays.configure(command=open_replay_library_dialog)

    suppress_persist = {"on": True}

    def _maybe_persist() -> None:
        if not suppress_persist["on"]:
            persist_current_settings()

    def on_mode_or_preset_change(*_, persist: bool = True) -> None:
        m = mode_var.get()
        mode_desc_var.set(L(f"mode_{m}_desc"))

        if m == "1v1":
            chk_1v3_human.pack_forget()
            lbl_a.configure(text=L("slot_p1_you"))
            lbl_b.configure(text=L("slot_p2_ai"))
            r_f2.pack_forget()
        elif m == "ai_vs_ai":
            chk_1v3_human.pack_forget()
            lbl_a.configure(text=L("slot_p1_ai"))
            lbl_b.configure(text=L("slot_p2_ai"))
            r_f2.pack_forget()
        elif m == "2v2":
            chk_1v3_human.pack_forget()
            lbl_a.configure(text=L("slot_p1_you"))
            lbl_b.configure(text=L("slot_p2_ally"))
            lbl_c.configure(text=L("slot_cp1"))
            lbl_d.configure(text=L("slot_cp2"))
            r_f2.pack(fill="x", pady=2, after=r_f1)
        else:
            chk_1v3_human.pack(anchor="w", pady=(3, 0))
            lbl_a.configure(text=L("slot_p1_you"))
            lbl_b.configure(text=L("slot_cp1"))
            lbl_c.configure(text=L("slot_cp2"))
            lbl_d.configure(text=L("slot_cp3"))
            r_f2.pack(fill="x", pady=2, after=r_f1)

        p = PRESET_MAP[preset_var.get()]
        preset_desc_var.set(L(f"preset_{p.key}_desc"))
        show_style = p.supports_styles and (m in ("1v1", "ai_vs_ai"))
        if show_style:
            style_row.pack(fill="x", pady=(5, 0), before=lbl_preset_desc)
        else:
            style_row.pack_forget()

        refresh_takeover_guide()
        if persist:
            _maybe_persist()

    def apply_language(new_lang: str | None = None, *, persist: bool = True) -> None:
        cur = new_lang if new_lang in I18N else lang_var.get()
        if cur not in I18N:
            cur = "en"

        # Capture canonical IDs BEFORE switching display strings so choices are 100% preserved!
        sel_a = char_label_to_id.get(slot_a_var.get(), "random")
        sel_b = char_label_to_id.get(slot_b_var.get(), "random")
        sel_c = char_label_to_id.get(slot_c_var.get(), "random")
        sel_d = char_label_to_id.get(slot_d_var.get(), "random")
        sel_st = stage_label_to_id.get(stage_var.get(), "random")
        sel_style_id = style_label_to_id.get(style_var.get(), init_style_id)

        prev_sup = suppress_persist["on"]
        suppress_persist["on"] = True
        try:
            lang_var.set(cur)
            fam = "Segoe UI" if cur == "en" else "Microsoft YaHei UI"
            for fobj in UI_FONTS:
                fobj.configure(family=fam)

            # Update language toggle pill highlight
            if cur == "zh":
                btn_lang_zh.configure(bg=ACCENT, fg="white", activebackground=ACCENT, activeforeground="white")
                btn_lang_en.configure(bg=CARD2, fg=MUTED, activebackground="#2b3d5c", activeforeground=FG)
            else:
                btn_lang_en.configure(bg=ACCENT, fg="white", activebackground=ACCENT, activeforeground="white")
                btn_lang_zh.configure(bg=CARD2, fg=MUTED, activebackground="#2b3d5c", activeforeground=FG)

            root.title(L("win_title"))
            hdr_title_lbl.configure(text=L("hdr_title"))
            hdr_sub_lbl.configure(text=L("hdr_sub"))
            btn_pick_rom.configure(text=L("btn_pick_rom"))
            btn_start.configure(text=L("btn_start"))
            btn_stop.configure(text=L("btn_stop"))
            btn_replays.configure(text=L("btn_replays"))
            bar_hotkeys_lbl.configure(text=L("bar_hotkeys"))

            lbl_card1.configure(text=L("card1_title"))
            for mkey, rb in mode_rbs.items():
                rb.configure(text=L(f"mode_{mkey}_title"))
            chk_1v3_human.configure(text=L("chk_1v3_human"))

            lbl_card2.configure(text=L("card2_title"))
            for pkey, rb in preset_rbs.items():
                rb.configure(text=L(f"preset_{pkey}_title"))
            lbl_style.configure(text=L("lbl_style"))

            # Rebuild style / char / stage comboboxes preserving canonical IDs
            new_styles = get_style_list(cur)
            style_label_to_id.clear()
            style_label_to_id.update({label: sid for sid, label, _ in new_styles})
            new_style_vals = [label for _, label, _ in new_styles]
            cb_style.configure(values=new_style_vals)
            style_var.set(next((lbl for sid, lbl, _ in new_styles if sid == sel_style_id), new_style_vals[0]))

            lbl_card3.configure(text=L("card3_title"))
            new_char_map = _build_char_map(cur)
            char_label_to_id.clear()
            char_label_to_id.update(new_char_map)
            id_to_char_lbl = {cid: lbl for lbl, cid in new_char_map.items()}
            new_char_vals = list(new_char_map.keys())
            for cb, var, sel_id in (
                (cb_a, slot_a_var, sel_a),
                (cb_b, slot_b_var, sel_b),
                (cb_c, slot_c_var, sel_c),
                (cb_d, slot_d_var, sel_d),
            ):
                cb.configure(values=new_char_vals)
                var.set(id_to_char_lbl.get(sel_id, new_char_vals[0]))

            new_stage_map = _build_stage_map(cur)
            stage_label_to_id.clear()
            stage_label_to_id.update(new_stage_map)
            id_to_stage_lbl = {sid: lbl for lbl, sid in new_stage_map.items()}
            new_stage_vals = list(new_stage_map.keys())
            cb_stage.configure(values=new_stage_vals)
            stage_var.set(id_to_stage_lbl.get(sel_st, new_stage_vals[0]))

            lbl_stage.configure(text=L("lbl_stage"))
            lbl_scheme.configure(text=L("lbl_scheme"))
            rb_wasd.configure(text=L("scheme_wasd"))
            rb_arrows.configure(text=L("scheme_arrows"))
            rb_custom.configure(text=L("scheme_custom"))
            btn_kb_cfg.configure(text=L("btn_kb_cfg"))
            btn_pad_cfg.configure(text=L("btn_pad_cfg"))
            lbl_zoom.configure(text=L("lbl_zoom"))
            chk_sound.configure(text=L("chk_sound"))
            chk_replay.configure(text=L("chk_replay"))
            chk_compat.configure(text=L("chk_compat"))

            lbl_right1.configure(text=L("right1_title"))
            lbl_right2.configure(text=L("right2_title"))
            tip_lbl.configure(text=L("tip_bottom"))
            takeover_txt.configure(wrap=("word" if cur == "en" else "char"))
            col_w = 11 if cur == "en" else 9
            for _lbl in (lbl_style, lbl_a, lbl_b, lbl_c, lbl_d, lbl_stage, lbl_scheme, lbl_btns_pad, lbl_zoom):
                _lbl.configure(width=col_w)

            on_mode_or_preset_change(persist=False)
            refresh_rom_banner()
            refresh_keymap()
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

    mode_var.trace_add("write", lambda *_: on_mode_or_preset_change(persist=True))
    preset_var.trace_add("write", lambda *_: on_mode_or_preset_change(persist=True))
    human_1v3_var.trace_add("write", refresh_takeover_guide)
    style_var.trace_add("write", lambda *_: _maybe_persist())
    key_scheme_var.trace_add("write", lambda *_: (refresh_keymap(), _maybe_persist()))
    zoom_var.trace_add("write", lambda *_: _maybe_persist())
    sound_var.trace_add("write", lambda *_: _maybe_persist())
    compat_manual_var.trace_add("write", lambda *_: _maybe_persist())
    record_replay_var.trace_add("write", lambda *_: _maybe_persist())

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
        p = PRESET_MAP[preset_var.get()]
        ckpt_path, tag = p.resolve_ckpt_and_tag(cur_mode)
        if not ckpt_path.exists():
            messagebox.showerror(L("err_no_model_title"), L("err_no_model_msg", path=ckpt_path))
            return

        stop_replay_viewer()
        persist_current_settings()
        btn_start.configure(state="disabled", bg="#263248")
        btn_stop.configure(state="normal")
        set_idle_status("status_starting", ACCENT_HI)

        a_val = char_label_to_id.get(slot_a_var.get(), "random")
        b_val = char_label_to_id.get(slot_b_var.get(), "random")
        c_val = char_label_to_id.get(slot_c_var.get(), "random")
        d_val = char_label_to_id.get(slot_d_var.get(), "random")
        st_val = stage_label_to_id.get(stage_var.get(), "random")
        sel_style = style_label_to_id.get(style_var.get(), -1)

        if cur_mode == "1v3":
            p1_c, p2_c, cp1_c, cp2_c, cp3_c = a_val, "random", b_val, c_val, d_val
        elif cur_mode == "2v2":
            p1_c, p2_c, cp1_c, cp2_c, cp3_c = a_val, b_val, c_val, d_val, "random"
        else:
            p1_c, p2_c, cp1_c, cp2_c, cp3_c = a_val, b_val, "random", "random", "random"

        sess = LiveBattleSession(
            mode=cur_mode,
            ckpt_path=ckpt_path,
            temperature=p.temperature,
            human_pause=p.human_pause,
            hud_tag=tag,
            rom_path=Path(info["abs_path"]),
            rom_crc32=info["crc32"],
            style_id=sel_style,
            p1_char=p1_c,
            ai_char=p2_c,
            cp1_char=cp1_c,
            cp2_char=cp2_c,
            cp3_char=cp3_c,
            stage=st_val,
            human_1v3_start=bool(human_1v3_var.get()),
            key_scheme=key_scheme_var.get(),
            custom_kb=custom_kb_state,
            custom_pad=custom_pad_state,
            zoom=int(zoom_var.get()),
            sound_on=bool(sound_var.get()),
            compat_manual=bool(compat_manual_var.get()),
            preset_key=p.key,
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

    # Measure tallest mode (1v3 + style row visible) so switching NEVER clips bottom bar!
    apply_language(init_lang, persist=False)
    mode_var.set("1v3")
    preset_var.set("agile")
    style_row.pack(fill="x", pady=(5, 0), before=lbl_preset_desc)
    on_mode_or_preset_change(persist=False)
    refresh_keymap()
    refresh_rom_banner()
    root.update_idletasks()

    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    req_w = max(1020, root.winfo_reqwidth() + 56)
    req_h = max(650, root.winfo_reqheight() + 26)
    win_w = min(req_w, max(900, sw - 80))
    win_h = min(req_h, max(590, sh - 90))
    pos_x = max(20, (sw - win_w) // 2)
    pos_y = max(20, (sh - win_h) // 2)

    # Restore saved mode & preset cleanly, then re-enable settings persistence
    mode_var.set(init_mode)
    preset_var.set(init_preset)
    on_mode_or_preset_change(persist=False)
    refresh_keymap()
    refresh_rom_banner()
    suppress_persist["on"] = False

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

    if rom_state.get("info"):
        set_idle_status("status_warming", ACCENT_HI)
    else:
        set_idle_status("status_ready_no_rom", ACCENT_HI)

    root.after(80, start_backend_preload)
    root.after(250, run_dep_check)

    root.mainloop()


def main() -> None:
    all_preset_choices = tuple(PRESET_MAP.keys()) + tuple(PRESET_ALIASES.keys())
    ap = argparse.ArgumentParser(description="Yu Yu Hakusho MD Live AI Battle Launcher")
    ap.add_argument("--nogui", action="store_true", help="Run directly from CLI without GUI")
    ap.add_argument("--lang", choices=("zh", "en"), default=None, help="Force UI language (zh or en)")
    ap.add_argument("--default-lang", choices=("zh", "en"), default=None, help="Fallback UI language if no saved preference")
    ap.add_argument("--mode", choices=("1v1", "2v2", "1v3", "ai_vs_ai"), default="1v1")
    ap.add_argument("--preset", choices=all_preset_choices, default="agile")
    ap.add_argument("--rom", type=Path, default=None, help="Path to Mega Drive ROM")
    ap.add_argument("--ckpt", type=Path, default=None)
    ap.add_argument("--temp", type=float, default=None)
    ap.add_argument("--style", type=int, default=-1, help="Style persona (-1=random, 0=rush, 1=zone, 2=trick, 3=counter)")
    ap.add_argument("--p1-char", type=str, default="random", help="random or role id (14..34)")
    ap.add_argument("--ai-char", "--p2-char", dest="ai_char", type=str, default="random", help="2P char: random or 14..34")
    ap.add_argument("--cp1-char", type=str, default="random", help="4P CP1 char: random or 14..34")
    ap.add_argument("--cp2-char", type=str, default="random", help="4P CP2 char: random or 14..34")
    ap.add_argument("--cp3-char", type=str, default="random", help="1v3 CP3 char: random or 14..34")
    ap.add_argument("--stage", type=str, default="random", help="random or even stage id (0..14)")
    ap.add_argument("--keys", choices=("wasd", "arrows"), default="wasd")
    ap.add_argument("--zoom", type=int, default=3)
    ap.add_argument("--nosound", action="store_true")
    ap.add_argument("--compat-manual", action="store_true")
    ap.add_argument("--no-replay", action="store_true", help="Disable automatic local replay recording")
    ap.add_argument("--chromeless", action="store_true")
    ap.add_argument("--test-frames", type=int, default=0, help="Auto-exit after N battle frames (for E2E test)")
    args = ap.parse_args()

    if not args.nogui:
        try:
            _console("[Launcher] Opening Yu Yu Hakusho: Makyou Toitsusen Live AI Launcher...")
            run_gui(default_lang=args.default_lang, force_lang=args.lang)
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

    sess = LiveBattleSession(
        mode=args.mode,
        ckpt_path=ckpt_path,
        temperature=temp,
        human_pause=preset.human_pause if args.ckpt is None else 0.0,
        hud_tag=hud_tag,
        rom_path=Path(rom_info["abs_path"]),
        rom_crc32=rom_info["crc32"],
        style_id=args.style,
        p1_char=args.p1_char,
        ai_char=args.ai_char,
        cp1_char=args.cp1_char,
        cp2_char=args.cp2_char,
        cp3_char=args.cp3_char,
        stage=args.stage,
        key_scheme=args.keys,
        zoom=args.zoom,
        sound_on=not args.nosound,
        compat_manual=args.compat_manual,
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
