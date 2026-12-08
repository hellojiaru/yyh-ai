# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Flexible Local Multi-Player Roster, Multi-Gamepad Poller & Controller Pairing Hub.

Clean modular companion to scripts/play_vs_ai.py (kept isolated from Mods Hub code):
  - Supports 4 match modes: 1v1 (2 seats), 2v2 (4 seats, 2v2), 1v3 (1 Boss vs 3), ffa (4P Free-For-All).
  - Every seat independently chooses Human, Neural AI (V3.0 4-tier / V5.0 Crowd / V6.4 / V3.3 / V2.3),
    or Official ROM Built-in CPU (SUPER / HARD / NORMAL / EASY).
  - Solves multi-controller matching & remapping with 6 decoupled physical devices:
    KB1, KB2, Pad #1..#4 (XInput/DirectInput aligned), interactive "Press Any Button to Claim Seat",
    cross-keyboard conflict detection, and shared-default + per-gamepad override layouts.
"""
from __future__ import annotations

import copy
import sys
import tkinter as tk
from dataclasses import dataclass, field
from tkinter import ttk
from typing import Any, Callable

# ---- Canonical Mode, Team & Brain Definitions ------------------------------

MATCH_MODES: tuple[tuple[str, str, str], ...] = (
    ("1v1", "1v1 单挑", "1v1 Duel"),
    ("2v2", "2v2 组队", "2v2 Team"),
    ("1v3", "1v3 围攻", "1v3 Boss"),
    ("ffa", "4人混战", "4P FFA"),
)

# Physical M68K Fighter Slot indices (0x8400, 0x8800, 0x8C00, 0x9000) used by each mode
# In 1v1, native 2P battle uses Slot 0 (Left) and Slot 3 (Right).
# In 2v2/1v3/ffa, native 4P battle uses Slots 0, 1, 2, 3 left-to-right!
MODE_ACTIVE_SLOTS: dict[str, tuple[int, ...]] = {
    "1v1": (0, 3),
    "2v2": (0, 1, 2, 3),
    "1v3": (0, 1, 2, 3),
    "ffa": (0, 1, 2, 3),
}

MODE_DEFAULT_TEAMS: dict[str, tuple[int, int, int, int]] = {
    "1v1": (1, 0, 0, 4),
    "2v2": (1, 1, 2, 2),
    "1v3": (1, 2, 2, 2),
    "ffa": (1, 2, 3, 4),
}

TEAM_META: dict[str, dict[int, tuple[str, str, str]]] = {
    # mode -> {slot_idx: (zh_badge, en_badge, accent_hex)}
    "1v1": {
        0: ("1P 蓝方", "1P Blue", "#38bdf8"),
        3: ("2P 红方", "2P Red", "#fb7185"),
    },
    "2v2": {
        0: ("1P 蓝队", "1P Blue", "#38bdf8"),
        1: ("2P 蓝队", "2P Blue", "#22d3ee"),
        2: ("3P 红队", "3P Red", "#fb7185"),
        3: ("4P 红队", "4P Red", "#f97316"),
    },
    "1v3": {
        0: ("1P 孤胆", "1P Boss", "#fbbf24"),
        1: ("2P 围攻", "2P Team", "#fb7185"),
        2: ("3P 围攻", "3P Team", "#f97316"),
        3: ("4P 围攻", "4P Team", "#e879f9"),
    },
    "ffa": {
        0: ("1P 蓝", "1P Blu", "#38bdf8"),
        1: ("2P 红", "2P Red", "#fb7185"),
        2: ("3P 金", "3P Gld", "#fbbf24"),
        3: ("4P 绿", "4P Grn", "#34d399"),
    },
}

# Brain catalog: (key, zh_label, en_label, kind, short_badge)
# kind: "human" | "ai" | "rom_cpu"
BRAIN_CATALOG: tuple[tuple[str, str, str, str, str], ...] = (
    ("human",       "👤 人类玩家",           "👤 Human Player",         "human",   "P"),
    ("v22_master",  "🤖 AI · V3.0S 宗师",    "🤖 AI · V3.0S Master",    "ai",      "V3.0S"),
    ("v22_pro",     "🤖 AI · V3.0A 高手",    "🤖 AI · V3.0A Pro",       "ai",      "V3.0A"),
    ("v22_veteran", "🤖 AI · V3.0B 进阶",    "🤖 AI · V3.0B Veteran",   "ai",      "V3.0B"),
    ("v22_casual",  "🤖 AI · V3.0C 休闲",    "🤖 AI · V3.0C Casual",    "ai",      "V3.0C"),
    ("v50_crowd",   "🤖 AI · V1.5 1v3专精",  "🤖 AI · V1.5 1v3 Spec",   "ai",      "V1.5"),
    ("agile",       "🤖 AI · V1.6 未禁止冲B", "🤖 AI · V1.6 No Dash-B Ban", "ai",  "V1.6"),
    ("rom_super",   "💻 原版 PC · 最高难度",  "💻 ROM CPU · SUPER",      "rom_cpu", "CP"),
    ("rom_hard",    "💻 原版 PC · 困难",      "💻 ROM CPU · HARD",       "rom_cpu", "CP"),
    ("rom_normal",  "💻 原版 PC · 普通",      "💻 ROM CPU · NORMAL",     "rom_cpu", "CP"),
    ("rom_easy",    "💻 原版 PC · 简单",      "💻 ROM CPU · EASY",       "rom_cpu", "CP"),
)

BRAIN_INFO: dict[str, tuple[str, str, str, str]] = {
    k: (zh, en, kind, badge) for k, zh, en, kind, badge in BRAIN_CATALOG
}

BRAIN_DESC_PILL: dict[str, tuple[str, str]] = {
    "v22_master":  ("纯胜率纯净 · 涌现4分身", "Pure-Win Clean · 4-Niche"),
    "v22_pro":     ("纯胜率纯净 · 涌现4分身", "Pure-Win Clean · 4-Niche"),
    "v22_veteran": ("纯胜率纯净 · 涌现4分身", "Pure-Win Clean · 4-Niche"),
    "v22_casual":  ("纯胜率纯净 · 涌现4分身", "Pure-Win Clean · 4-Niche"),
    "v50_crowd":   ("1v3 / 多人团战专精",  "1v3 / Crowd Spec"),
    "agile":       ("未禁止冲B · 随机流派","Dash-B · Random"),
    "rom_super":   ("1994 原版内置 AI",    "1994 Native CPU"),
    "rom_hard":    ("1994 原版内置 AI",    "1994 Native CPU"),
    "rom_normal":  ("1994 原版内置 AI",    "1994 Native CPU"),
    "rom_easy":    ("1994 原版内置 AI",    "1994 Native CPU"),
}

ROM_DIFF_VALUES: dict[str, int] = {
    "rom_easy": 0,
    "rom_normal": 2,
    "rom_hard": 4,
    "rom_super": 6,
}

# Physical devices selectable for any human seat
DEVICE_KEYS: tuple[str, ...] = ("auto", "kb1", "kb2", "pad0", "pad1", "pad2", "pad3")

# Default Keyboard 2 presets (zero overlap with default KB1 WASD+JKL/UIO!)
KB2_PRESET_NUMPAD: dict[str, str] = {
    "Up": "Up", "Down": "Down", "Left": "Left", "Right": "Right",
    "A": "Keypad1", "B": "Keypad2", "C": "Keypad3",
    "X": "Keypad4", "Y": "Keypad5", "Z": "Keypad6",
    "Start": "Keypad0", "Mode": "KeypadEnter",
}

KB2_PRESET_TKL: dict[str, str] = {
    "Up": "Up", "Down": "Down", "Left": "Left", "Right": "Right",
    "A": "Comma", "B": "Period", "C": "Slash",
    "X": "Semicolon", "Y": "Apostrophe", "Z": "RightBracket",
    "Start": "RShift", "Mode": "Backspace",
}

# 1-Click Scenario Chips per Mode: (id, zh_title, en_title, brains_by_active_seat, devices_by_active_seat)
QUICK_SCENARIOS: dict[str, tuple[tuple[str, str, str, tuple[str, ...], tuple[str, ...]], ...]] = {
    "1v1": (
        ("p_vs_v24",  "人机单挑",     "1P vs AI",      ("human", "v22_pro"),     ("auto", "auto")),
        ("p_vs_p",    "本地双人对战", "Local 2P VS",   ("human", "human"),       ("auto", "auto")),
        ("p_vs_rom",  "挑战原版最高PC","vs ROM SUPER", ("human", "rom_super"),   ("auto", "auto")),
        ("ai_vs_ai",  "AI 巅峰内战",  "AI vs AI",      ("v22_master", "agile"),  ("auto", "auto")),
    ),
    "2v2": (
        ("coop_ai",   "1人+AI vs 双AI",   "1P+AI vs 2AI",   ("human", "v50_crowd", "v50_crowd", "rom_super"), ("auto", "auto", "auto", "auto")),
        ("2p_vs_2ai", "双人合作打AI",     "2P Co-op vs AI", ("human", "human", "v50_crowd", "v22_pro"),       ("auto", "auto", "auto", "auto")),
        ("1p1ai_vs",  "1人1AI vs 1人1AI", "1P+AI vs 1P+AI", ("human", "v22_pro", "human", "agile"),           ("auto", "auto", "auto", "auto")),
        ("4p_team",   "4人本地双打",      "4P Local 2v2",   ("human", "human", "human", "human"),             ("auto", "auto", "auto", "auto")),
        ("4ai_team",  "全AI双打观战",     "4 AI Watch",     ("v22_master", "v50_crowd", "agile", "rom_super"),("auto", "auto", "auto", "auto")),
    ),
    "1v3": (
        ("h_1v3",     "人类 1挑3",     "Human 1v3",      ("human", "v22_casual", "rom_super", "rom_super"),   ("auto", "auto", "auto", "auto")),
        ("3h_boss",   "3人合作打Boss", "3P vs AI Boss",  ("v50_crowd", "human", "human", "human"),            ("auto", "auto", "auto", "auto")),
        ("ai_1v3",    "AI 1挑3观战",   "AI 1v3 Watch",   ("v50_crowd", "rom_super", "rom_super", "rom_super"),("auto", "auto", "auto", "auto")),
    ),
    "ffa": (
        ("1p_3ai",    "1人 vs 3AI混战", "1P vs 3 AI FFA", ("human", "v50_crowd", "v22_pro", "agile"),         ("auto", "auto", "auto", "auto")),
        ("2p_2ai",    "2人+2AI混战",    "2P + 2AI FFA",   ("human", "human", "v50_crowd", "rom_super"),       ("auto", "auto", "auto", "auto")),
        ("4p_ffa",    "4人同屏大混战",  "4P Couch FFA",   ("human", "human", "human", "human"),               ("auto", "auto", "auto", "auto")),
        ("4ai_ffa",   "4AI 大逃杀观战", "4 AI Royal",     ("v22_master", "agile", "v50_crowd", "rom_super"),  ("auto", "auto", "auto", "auto")),
    ),
}


@dataclass
class SeatConfig:
    slot: int                  # Physical M68K fighter slot 0..3
    char_id: str = "random"    # "random" or "14".."34"
    brain: str = "human"       # Key in BRAIN_INFO
    device: str = "auto"       # "auto" | "kb1" | "kb2" | "pad0".."pad3"
    style_id: int = -1         # -1=random, 0..3 (for V2.4 / V6.4)

    @property
    def brain_kind(self) -> str:
        return BRAIN_INFO.get(self.brain, ("", "", "human", "P"))[2]

    @property
    def short_badge(self) -> str:
        return BRAIN_INFO.get(self.brain, ("", "", "human", "P"))[3]

    def to_dict(self) -> dict[str, Any]:
        return {
            "slot": int(self.slot),
            "char_id": str(self.char_id),
            "brain": str(self.brain),
            "device": str(self.device),
            "style_id": int(self.style_id),
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any], default_slot: int) -> "SeatConfig":
        brain = str(d.get("brain") or "human")
        if brain in ("pragmatic", "sparring"):
            brain = "v22_pro"
        elif brain not in BRAIN_INFO:
            brain = "human"
        dev = str(d.get("device") or "auto")
        if dev not in DEVICE_KEYS:
            dev = "auto"
        try:
            raw_style = int(d.get("style_id", -1))
        except (TypeError, ValueError):
            raw_style = -1
        style_id = raw_style if raw_style in (-1, 0, 1, 2, 3) else -1
        return cls(
            slot=int(d.get("slot", default_slot)),
            char_id=str(d.get("char_id") or "random"),
            brain=brain,
            device=dev,
            style_id=style_id,
        )


def default_seats_for_mode(mode: str) -> dict[int, SeatConfig]:
    """Return clean default SeatConfigs keyed by physical M68K slot 0..3."""
    if mode == "2v2":
        return {
            0: SeatConfig(0, "random", "human", "auto"),
            1: SeatConfig(1, "random", "v50_crowd", "auto"),
            2: SeatConfig(2, "random", "v50_crowd", "auto"),
            3: SeatConfig(3, "random", "rom_super", "auto"),
        }
    if mode == "1v3":
        return {
            0: SeatConfig(0, "random", "v50_crowd", "auto"),
            1: SeatConfig(1, "random", "rom_super", "auto"),
            2: SeatConfig(2, "random", "rom_super", "auto"),
            3: SeatConfig(3, "random", "rom_super", "auto"),
        }
    if mode == "ffa":
        return {
            0: SeatConfig(0, "random", "human", "auto"),
            1: SeatConfig(1, "random", "v50_crowd", "auto"),
            2: SeatConfig(2, "random", "v22_pro", "auto"),
            3: SeatConfig(3, "random", "agile", "auto"),
        }
    return {
        0: SeatConfig(0, "random", "human", "auto"),
        3: SeatConfig(3, "random", "v22_pro", "auto"),
    }


def brain_supports_style(brain: str) -> bool:
    return brain in ("v22_master", "v22_pro", "v22_veteran", "v22_casual", "agile")


def brain_label(brain: str, lang: str = "zh") -> str:
    info = BRAIN_INFO.get(brain)
    if not info:
        return brain
    return info[1] if lang == "en" else info[0]


def device_label(dev: str, lang: str = "zh", connected_pads: dict[int, dict[str, Any]] | None = None) -> str:
    if dev == "auto":
        return "Auto (Smart)" if lang == "en" else "⚡ 自动分配"
    if dev == "kb1":
        return "⌨ Keyboard 1" if lang == "en" else "⌨ 键盘 1 (主)"
    if dev == "kb2":
        return "⌨ Keyboard 2" if lang == "en" else "⌨ 键盘 2 (副)"
    if dev == "kb1_pad0":
        return "⌨ KB1 + 🎮 Pad #1" if lang == "en" else "⌨ 键盘1 + 🎮 手柄#1"
    if dev.startswith("pad") and len(dev) == 4 and dev[3].isdigit():
        idx = int(dev[3])
        is_conn = bool(connected_pads and connected_pads.get(idx, {}).get("connected"))
        dot = "● " if is_conn else "○ "
        return f"{dot}Pad #{idx + 1}" if lang == "en" else f"{dot}手柄 #{idx + 1}"
    return dev


def resolve_seat_devices(
    mode: str,
    seats: dict[int, SeatConfig],
    connected_pads: dict[int, dict[str, Any]] | None = None,
) -> tuple[dict[int, str], list[str]]:
    """Resolve every active Human seat's concrete device ('kb1'|'kb2'|'kb1_pad0'|'pad0'..'pad3').

    Returns (slot_to_concrete_dev, warning_keys_or_msgs).
    Guarantees:
      - Solo human on 'auto' -> 'kb1_pad0' (seamless single-player keyboard + gamepad plug-and-play!)
      - Multi-human -> ZERO cross-talk: explicit devices honored first, remaining 'auto' seats
        assigned free physical devices cleanly (preferring connected pads, then kb1, then kb2).
    """
    active_slots = MODE_ACTIVE_SLOTS.get(mode, (0, 3))
    human_slots = [s for s in active_slots if s in seats and seats[s].brain_kind == "human"]
    resolved: dict[int, str] = {}
    warnings: list[str] = []

    if not human_slots:
        return resolved, warnings

    conn_pad_keys = [
        f"pad{i}" for i in range(4)
        if connected_pads and connected_pads.get(i, {}).get("connected")
    ]

    if len(human_slots) == 1:
        s0 = human_slots[0]
        req = seats[s0].device
        resolved[s0] = "kb1_pad0" if req == "auto" else req
        return resolved, warnings

    # Multi-human: claim explicit devices first
    claimed: dict[str, list[int]] = {}
    auto_slots: list[int] = []
    for s in human_slots:
        req = seats[s].device
        if req == "auto":
            auto_slots.append(s)
        else:
            resolved[s] = req
            claimed.setdefault(req, []).append(s)

    for dev_k, slist in claimed.items():
        if len(slist) > 1:
            warnings.append(f"dup_device:{dev_k}:{','.join(str(x + 1) for x in slist)}")

    # Build priority pool for remaining auto slots
    # If enough gamepads are connected for all remaining auto seats, hand out gamepads first!
    used_devs = set(claimed.keys())
    free_conn_pads = [p for p in conn_pad_keys if p not in used_devs]
    if len(free_conn_pads) >= len(auto_slots):
        pool = list(free_conn_pads) + ["kb1", "kb2", "pad0", "pad1", "pad2", "pad3"]
    else:
        # Mixed keyboard + gamepad couch play: KB1, connected pads, KB2, remaining pads
        pool = ["kb1"] + list(free_conn_pads) + ["kb2", "pad0", "pad1", "pad2", "pad3"]

    for s in auto_slots:
        picked = next((d for d in pool if d not in used_devs), "kb1")
        resolved[s] = picked
        used_devs.add(picked)

    return resolved, warnings


def compute_rom_difficulty(mode: str, seats: dict[int, SeatConfig]) -> int:
    """Compute M68K 0xFF13 difficulty byte (0=Easy, 2=Normal, 4=Hard, 6=Super) from active ROM CPU seats."""
    active_slots = MODE_ACTIVE_SLOTS.get(mode, (0, 3))
    diffs = [
        ROM_DIFF_VALUES[seats[s].brain]
        for s in active_slots
        if s in seats and seats[s].brain in ROM_DIFF_VALUES
    ]
    return max(diffs) if diffs else 6


def find_kb_collisions(kb1: dict[str, str], kb2: dict[str, str]) -> list[tuple[str, str, str]]:
    """Return list of (key_token, kb1_action, kb2_action) where KB1 and KB2 share the same key."""
    inv1: dict[str, str] = {}
    for act, tok in kb1.items():
        if tok:
            inv1[tok.strip().lower()] = act
    hits: list[tuple[str, str, str]] = []
    for act2, tok2 in kb2.items():
        t = (tok2 or "").strip()
        if t and t.lower() in inv1:
            hits.append((t, inv1[t.lower()], act2))
    return hits


# ---- Multi-Device Real-Time Windows Gamepad Poller (All 4 Ports!) ----------

class MultiGamepadPoller:
    """Zero-dependency Windows XInput (0..3) + WinMM DirectInput (0..3) multi-controller poller.

    Unlike single-pad pollers, scans ALL 4 physical controller ports simultaneously and aligns
    pad index 0..3 with SDL2's SDL_GameControllerGetPlayerIndex(0..3)!
    """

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

    def poll_all(self, lang: str = "zh") -> dict[int, dict[str, Any]]:
        """Return {0..3: {'connected': bool, 'kind': str, 'name': str, 'pressed': list[str]}}."""
        out: dict[int, dict[str, Any]] = {
            i: {"connected": False, "kind": "", "name": "", "pressed": []} for i in range(4)
        }
        if sys.platform != "win32":
            return out

        import ctypes
        from ctypes import wintypes

        # 1. XInput ports 0..3 (exact 1:1 with SDL2 GameControllerGetPlayerIndex!)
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

            bit_map = (
                (0x0001, "DpadUp"), (0x0002, "DpadDown"),
                (0x0004, "DpadLeft"), (0x0008, "DpadRight"),
                (0x0010, "Start"), (0x0020, "Back"),
                (0x0040, "LeftThumb"), (0x0080, "RightThumb"),
                (0x0100, "LeftShoulder"), (0x0200, "RightShoulder"),
                (0x1000, "A"), (0x2000, "B"), (0x4000, "X"), (0x8000, "Y"),
            )

            for idx in range(4):
                st = XINPUT_STATE()
                if self._xinput.XInputGetState(idx, ctypes.byref(st)) == 0:
                    gp = st.Gamepad
                    pfx = f"X{idx + 1} "
                    pressed: list[str] = []
                    for mask, bname in bit_map:
                        if gp.wButtons & mask:
                            pressed.append(pfx + bname)
                    if gp.bLeftTrigger > 120:
                        pressed.append(pfx + "LeftTrigger")
                    if gp.bRightTrigger > 120:
                        pressed.append(pfx + "RightTrigger")
                    if gp.sThumbLY > 18000:
                        pressed.append(pfx + "LStickUp")
                    elif gp.sThumbLY < -18000:
                        pressed.append(pfx + "LStickDown")
                    if gp.sThumbLX < -18000:
                        pressed.append(pfx + "LStickLeft")
                    elif gp.sThumbLX > 18000:
                        pressed.append(pfx + "LStickRight")
                    if gp.sThumbRY > 18000:
                        pressed.append(pfx + "RStickUp")
                    elif gp.sThumbRY < -18000:
                        pressed.append(pfx + "RStickDown")
                    if gp.sThumbRX < -18000:
                        pressed.append(pfx + "RStickLeft")
                    elif gp.sThumbRX > 18000:
                        pressed.append(pfx + "RStickRight")
                    nm = f"Xbox / XInput #{idx + 1}" if lang == "en" else f"Xbox / XInput 手柄 #{idx + 1}"
                    out[idx] = {"connected": True, "kind": "xinput", "name": nm, "pressed": pressed}

        # 2. DirectInput / Legacy USB Gamepads via winmm (fill any slots not already claimed by XInput)
        # Note: On Windows, XInput controllers ALSO appear in joyGetPosEx, so only inspect joyGetPosEx
        # when fewer than 4 XInput pads exist and count extra non-XInput pads cleanly.
        xinput_count = sum(1 for i in range(4) if out[i]["connected"])
        if self._winmm is not None and xinput_count == 0:
            class JOYINFOEX(ctypes.Structure):
                _fields_ = [
                    ("dwSize", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                    ("dwXpos", wintypes.DWORD), ("dwYpos", wintypes.DWORD),
                    ("dwZpos", wintypes.DWORD), ("dwRpos", wintypes.DWORD),
                    ("dwUpos", wintypes.DWORD), ("dwVpos", wintypes.DWORD),
                    ("dwButtons", wintypes.DWORD), ("dwButtonNumber", wintypes.DWORD),
                    ("dwPOV", wintypes.DWORD), ("dwReserved1", wintypes.DWORD),
                    ("dwReserved2", wintypes.DWORD),
                ]

            for jid in range(4):
                ji = JOYINFOEX()
                ji.dwSize = ctypes.sizeof(JOYINFOEX)
                ji.dwFlags = 0xFF
                if self._winmm.joyGetPosEx(jid, ctypes.byref(ji)) == 0:
                    pfx = f"J{jid + 1} "
                    pressed = []
                    for b in range(16):
                        if ji.dwButtons & (1 << b):
                            pressed.append(f"{pfx}B{b + 1}")
                    pov = int(ji.dwPOV)
                    if pov != 65535:
                        if pov <= 2250 or pov >= 33750:
                            pressed.append(pfx + "POV1U")
                        elif 6750 <= pov <= 11250:
                            pressed.append(pfx + "POV1R")
                        elif 15750 <= pov <= 20250:
                            pressed.append(pfx + "POV1D")
                        elif 24750 <= pov <= 29250:
                            pressed.append(pfx + "POV1L")
                    nm = f"USB Gamepad #{jid + 1}" if lang == "en" else f"通用 USB 手柄 #{jid + 1}"
                    out[jid] = {"connected": True, "kind": "dinput", "name": nm, "pressed": pressed}

        return out


def normalize_pad_token_to_generic(tok: str) -> str:
    """Normalize 'X2 A' -> 'X1 A' and 'J3 B1' -> 'J1 B1' so one layout works on ANY gamepad port."""
    t = str(tok or "").strip()
    if len(t) >= 3 and t[0] in ("X", "x", "J", "j") and t[1] in ("1", "2", "3", "4") and t[2] == " ":
        return f"{t[0].upper()}1 {t[3:].strip()}"
    return t


# ---- Unified Multi-Player Controller & Keybind Hub Dialog ------------------

def open_controller_hub_dialog(
    root: tk.Tk,
    *,
    lang: str,
    mode: str,
    seats: dict[int, SeatConfig],
    kb1_state: dict[str, str],
    kb2_state: dict[str, str],
    pad_default_state: dict[str, list[str]],
    pad_overrides_state: dict[int, dict[str, list[str]]],
    kb_actions: tuple[tuple[str, str, str], ...],
    kb_preset_wasd: dict[str, str],
    kb_preset_arrows: dict[str, str],
    pad_preset_default: dict[str, list[str]],
    pad_preset_triggers: dict[str, list[str]],
    format_kb_token: Callable[[str], str],
    format_pad_tokens: Callable[[list[str], str], str],
    tk_event_to_bizhawk: Callable[[Any], str | None],
    get_kb_action_label: Callable[[str, str, str], str],
    theme: dict[str, Any],
    on_save: Callable[[dict[str, str], dict[str, str], dict[str, list[str]], dict[int, dict[str, list[str]]], dict[int, str]], None],
    initial_tab: str = "pair",
    apply_icon: Callable[[tk.Toplevel], None] | None = None,
) -> None:
    """Open the unified 3-tab Multi-Player Controller Pairing & Remapping Hub."""
    is_en = (lang == "en")
    BG = theme["BG"]
    HDR_BG = theme["HDR_BG"]
    CARD = theme["CARD"]
    CARD2 = theme["CARD2"]
    BORDER = theme["BORDER"]
    FG = theme["FG"]
    MUTED = theme["MUTED"]
    ACCENT = theme["ACCENT"]
    ACCENT_HI = theme["ACCENT_HI"]
    GREEN = theme["GREEN"]
    GOLD = theme["GOLD"]
    RED = theme["RED"]
    FONT_H2 = theme["FONT_H2"]
    FONT_BODY = theme["FONT_BODY"]
    FONT_BOLD = theme["FONT_BOLD"]
    FONT_SMALL = theme["FONT_SMALL"]
    FONT_MONO = theme["FONT_MONO"]

    dlg = tk.Toplevel(root)
    dlg.title(
        "Multi-Player Controller & Keybind Hub"
        if is_en else "🎮 多人控制器配对与按键配置中心"
    )
    if apply_icon is not None:
        dlg.after(10, lambda d=dlg: apply_icon(d))
    dlg.configure(bg=BG)
    dlg.transient(root)
    dlg.grab_set()
    dlg.resizable(True, True)

    poller = MultiGamepadPoller()
    work_kb1 = dict(kb1_state)
    work_kb2 = dict(kb2_state)
    work_pad_def = {k: list(v) for k, v in pad_default_state.items()}
    work_pad_ov = {
        int(pi): {k: list(v) for k, v in pmap.items()}
        for pi, pmap in pad_overrides_state.items()
        if isinstance(pmap, dict)
    }
    active_slots = MODE_ACTIVE_SLOTS.get(mode, (0, 3))
    work_seat_dev: dict[int, str] = {
        s: seats[s].device for s in active_slots if s in seats
    }

    closed = {"v": False}
    live_pads: dict[int, dict[str, Any]] = poller.poll_all(lang)

    # Header + Tab Switcher
    hdr = tk.Frame(dlg, bg=HDR_BG, padx=16, pady=10)
    hdr.pack(fill="x")
    tk.Label(
        hdr,
        text=(
            "🎮 Multi-Player Controller & Keybind Center"
            if is_en else "🎮 多人控制器配对与按键配置中心"
        ),
        font=FONT_H2,
        bg=HDR_BG,
        fg=FG,
    ).pack(side="left")
    tk.Label(
        hdr,
        text=(
            "Up to 4 players: mix Keyboard 1 + Keyboard 2 + Gamepads #1–#4 freely!"
            if is_en else "最多支持 4 人同屏：键盘1 / 键盘2 / 手柄 #1~#4 自由混搭，彻底零串键！"
        ),
        font=FONT_SMALL,
        bg=HDR_BG,
        fg=GOLD,
    ).pack(side="right")

    tab_bar = tk.Frame(dlg, bg=BG)
    tab_bar.pack(fill="x", padx=16, pady=(10, 6))

    content = tk.Frame(dlg, bg=BG, padx=16, pady=4)
    content.pack(fill="both", expand=True)

    tab_pair = tk.Frame(content, bg=BG)
    tab_kb = tk.Frame(content, bg=BG)
    tab_pad = tk.Frame(content, bg=BG)
    tab_frames = {"pair": tab_pair, "kb": tab_kb, "pad": tab_pad}
    tab_btns: dict[str, tk.Button] = {}
    cur_tab = {"k": initial_tab if initial_tab in tab_frames else "pair"}

    # Listening states (mutually exclusive across tabs)
    pair_listen: dict[str, Any] = {"slot": None}
    kb_listen: dict[str, Any] = {"act": None, "profile": 0}
    pad_listen: dict[str, Any] = {"act": None, "scope": "shared", "last_pressed": set()}

    # ================= TAB 1: LIVE DEVICE MONITOR & SEAT PAIRING ==============
    tk.Label(
        tab_pair,
        text=(
            "1. Live Connected Devices (Press any button on a gamepad to identify its #port!)"
            if is_en else "一、实时检测已连接设备（按下手中手柄任意键，对应卡片立刻亮绿，秒认几号手柄！）"
        ),
        font=FONT_BOLD,
        bg=BG,
        fg=ACCENT_HI,
    ).pack(anchor="w", pady=(0, 6))

    dev_strip = tk.Frame(tab_pair, bg=BG)
    dev_strip.pack(fill="x", pady=(0, 10))
    for ci in range(4):
        dev_strip.columnconfigure(ci, weight=1)

    pad_cards: dict[int, tuple[tk.Frame, tk.Label, tk.Label]] = {}
    for pi in range(4):
        card = tk.Frame(dev_strip, bg=CARD, padx=10, pady=8, highlightbackground=BORDER, highlightthickness=1)
        card.grid(row=0, column=pi, sticky="nsew", padx=(0 if pi == 0 else 6, 0))
        l_title = tk.Label(card, text=f"🎮 {'Pad' if is_en else '手柄'} #{pi + 1}", font=FONT_BOLD, bg=CARD, fg=MUTED, anchor="w")
        l_title.pack(fill="x")
        l_state = tk.Label(card, text=("Not connected" if is_en else "未连接"), font=FONT_SMALL, bg=CARD, fg=MUTED, anchor="w")
        l_state.pack(fill="x", pady=(2, 0))
        pad_cards[pi] = (card, l_title, l_state)

    # Seat Pairing Table
    seat_hdr = tk.Frame(tab_pair, bg=BG)
    seat_hdr.pack(fill="x", pady=(2, 6))
    tk.Label(
        seat_hdr,
        text=(
            f"2. Assign Controllers to Active Human Seats ({mode.upper()})"
            if is_en else f"二、为当前对局 ({mode.upper()}) 的人类玩家分配控制器"
        ),
        font=FONT_BOLD,
        bg=BG,
        fg=GOLD,
    ).pack(side="left")

    pair_hint_var = tk.StringVar(
        value=(
            "Tip: Click 'Press to Bind' next to a player, then press ANY button on their gamepad (or W for KB1 / ↑ for KB2)."
            if is_en else "提示：点某玩家右侧的「按下按键绑定」，再按手中手柄任意键（或按 W 绑键盘1 / 按 ↑ 绑键盘2）即可瞬间配对！"
        )
    )
    pair_hint_lbl = tk.Label(tab_pair, textvariable=pair_hint_var, font=FONT_SMALL, bg=CARD2, fg=MUTED, padx=10, pady=6, anchor="w", justify="left")
    pair_hint_lbl.pack(fill="x", pady=(0, 8))

    seats_box = tk.Frame(tab_pair, bg=CARD, padx=12, pady=10, highlightbackground=BORDER, highlightthickness=1)
    seats_box.pack(fill="x")

    seat_dev_vars: dict[int, tk.StringVar] = {}
    seat_dev_cbs: dict[int, ttk.Combobox] = {}
    seat_bind_btns: dict[int, tk.Button] = {}
    seat_resolved_lbls: dict[int, tk.Label] = {}
    dev_lbl_to_key: dict[str, str] = {}
    dev_key_to_lbl: dict[str, str] = {}

    def _rebuild_dev_maps() -> list[str]:
        dev_lbl_to_key.clear()
        dev_key_to_lbl.clear()
        vals: list[str] = []
        for dk in DEVICE_KEYS:
            lb = device_label(dk, lang, live_pads)
            dev_lbl_to_key[lb] = dk
            dev_key_to_lbl[dk] = lb
            vals.append(lb)
        return vals

    dev_choices = _rebuild_dev_maps()
    human_slots_in_mode = [s for s in active_slots if s in seats and seats[s].brain_kind == "human"]

    def _refresh_pair_rows() -> None:
        nonlocal dev_choices
        dev_choices = _rebuild_dev_maps()
        temp_seats = {
            s: SeatConfig(s, seats[s].char_id, seats[s].brain, work_seat_dev.get(s, seats[s].device), seats[s].style_id)
            for s in active_slots if s in seats
        }
        resolved, warns = resolve_seat_devices(mode, temp_seats, live_pads)
        for s, cb in seat_dev_cbs.items():
            cb.configure(values=dev_choices)
            dk = work_seat_dev.get(s, "auto")
            seat_dev_vars[s].set(dev_key_to_lbl.get(dk, dev_choices[0]))
            eff = resolved.get(s, "")
            eff_txt = (
                f"→ {device_label(eff, lang, live_pads)}"
                if eff else ""
            )
            seat_resolved_lbls[s].configure(text=eff_txt)
            btn = seat_bind_btns[s]
            if pair_listen["slot"] == s:
                btn.configure(
                    text=("⏳ Waiting input..." if is_en else "⏳ 请按手柄键 / W / ↑ ..."),
                    bg="#78350f",
                    fg="#fde68a",
                )
            else:
                btn.configure(
                    text=("🎯 Press to Bind" if is_en else "🎯 按任意键绑定"),
                    bg="#243452",
                    fg=GOLD,
                )
        if warns and pair_listen["slot"] is None:
            pair_hint_var.set(
                "⚠ Warning: Two players share the same physical controller! Assign distinct devices or click Auto-Assign."
                if is_en else "⚠ 注意：检测到有两位玩家绑定了同一个控制器！请为他们分配不同设备，或点右上角「智能自动分配」。"
            )
            pair_hint_lbl.configure(fg="#fbbf24")
        elif pair_listen["slot"] is None:
            kb_cols = find_kb_collisions(work_kb1, work_kb2)
            both_kb = ("kb1" in resolved.values()) and ("kb2" in resolved.values())
            if both_kb and kb_cols:
                tok, a1, a2 = kb_cols[0]
                pair_hint_var.set(
                    f"⚠ KB1 & KB2 key conflict on [{format_kb_token(tok)}] ({a1} vs {a2})! Fix in the Keyboard tab."
                    if is_en else f"⚠ 键盘 1 与键盘 2 存在键位冲突：[{format_kb_token(tok)}]（{a1} 与 {a2}），请到「双键盘改键」页签修正！"
                )
                pair_hint_lbl.configure(fg="#fbbf24")
            else:
                pair_hint_var.set(
                    "All human seats have clean, isolated devices — zero cross-talk guaranteed."
                    if is_en else "所有人类席位设备隔离清晰，互不串键！点击「按任意键绑定」可快速重配手柄。"
                )
                pair_hint_lbl.configure(fg=GREEN)

    def _assign_device_to_slot(target_slot: int, new_dev: str) -> None:
        """Assign device to target_slot; if another human slot explicitly held it, swap cleanly!"""
        old_dev = work_seat_dev.get(target_slot, "auto")
        if new_dev != "auto":
            for other_s in human_slots_in_mode:
                if other_s != target_slot and work_seat_dev.get(other_s) == new_dev:
                    work_seat_dev[other_s] = old_dev if old_dev != new_dev else "auto"
        work_seat_dev[target_slot] = new_dev
        pair_listen["slot"] = None
        _refresh_pair_rows()

    def _auto_assign_all() -> None:
        pair_listen["slot"] = None
        for s in human_slots_in_mode:
            work_seat_dev[s] = "auto"
        _refresh_pair_rows()

    tk.Button(
        seat_hdr,
        text=("⚡ Smart Auto-Assign" if is_en else "⚡ 智能自动分配"),
        font=FONT_SMALL,
        bg="#1e3a5f",
        fg=ACCENT_HI,
        activebackground=ACCENT,
        activeforeground="white",
        relief="flat",
        padx=10,
        pady=3,
        cursor="hand2",
        command=_auto_assign_all,
    ).pack(side="right")

    if not human_slots_in_mode:
        tk.Label(
            seats_box,
            text=(
                "Current match has 0 human seats (all AI / ROM CPU). Switch any seat to 'Human' on the main screen to pair controllers."
                if is_en else "当前对局全部为 AI / 原版电脑观战模式（0 人类玩家）。如需多人操控，请在主界面将任意席位切换为「人类玩家」。"
            ),
            font=FONT_BODY,
            bg=CARD,
            fg=MUTED,
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=6)
    else:
        tmeta = TEAM_META.get(mode, TEAM_META["1v1"])
        for row_idx, s in enumerate(human_slots_in_mode):
            r = tk.Frame(seats_box, bg=CARD)
            r.pack(fill="x", pady=4)
            zh_b, en_b, col_hex = tmeta.get(s, (f"{s + 1}P", f"{s + 1}P", ACCENT_HI))
            tk.Label(
                r,
                text=(en_b if is_en else zh_b),
                font=FONT_BOLD,
                bg=CARD2,
                fg=col_hex,
                width=10,
                pady=4,
            ).pack(side="left", padx=(0, 10))
            sv = tk.StringVar(value=dev_key_to_lbl.get(work_seat_dev.get(s, "auto"), dev_choices[0]))
            seat_dev_vars[s] = sv
            cb = ttk.Combobox(r, textvariable=sv, values=dev_choices, state="readonly", width=18, font=FONT_SMALL, style="Dark.TCombobox")
            cb.pack(side="left", padx=(0, 8))
            seat_dev_cbs[s] = cb

            def _on_dev_pick(_ev, sl=s, v=sv, w=cb) -> None:
                w.selection_clear()
                dk = dev_lbl_to_key.get(v.get(), "auto")
                _assign_device_to_slot(sl, dk)

            cb.bind("<<ComboboxSelected>>", _on_dev_pick)

            def _start_pair_listen(sl=s) -> None:
                pair_listen["slot"] = None if pair_listen["slot"] == sl else sl
                if pair_listen["slot"] is not None:
                    pair_hint_var.set(
                        "Listening... Press ANY button on the gamepad you want for this player, or press [W] for KB1 / [↑] for KB2 (Esc to cancel)."
                        if is_en else "正在监听：请按下该玩家手中手柄的【任意按键】自动绑定；或按 [W] 绑定键盘1、按 [↑] 绑定键盘2（Esc 取消）。"
                    )
                    pair_hint_lbl.configure(fg=GOLD)
                _refresh_pair_rows()

            b_bind = tk.Button(
                r,
                text=("🎯 Press to Bind" if is_en else "🎯 按任意键绑定"),
                font=FONT_SMALL,
                bg="#243452",
                fg=GOLD,
                activebackground=ACCENT,
                activeforeground="white",
                relief="flat",
                padx=10,
                pady=3,
                takefocus=0,
                cursor="hand2",
                command=_start_pair_listen,
            )
            b_bind.pack(side="left", padx=(0, 10))
            seat_bind_btns[s] = b_bind

            l_eff = tk.Label(r, text="", font=FONT_SMALL, bg=CARD, fg=GREEN, anchor="w")
            l_eff.pack(side="left", fill="x", expand=True)
            seat_resolved_lbls[s] = l_eff

    # ================= TAB 2: DUAL KEYBOARD REMAPPING (KB1 & KB2) =============
    kb_top = tk.Frame(tab_kb, bg=BG)
    kb_top.pack(fill="x", pady=(0, 8))
    kb_prof_var = tk.IntVar(value=0)
    kb_prof_btns: dict[int, tk.Button] = {}
    kb_btn_widgets: dict[str, tk.Button] = {}

    kb_hint_var = tk.StringVar(
        value=(
            "Click any action, then press a keyboard key to bind (Esc cancels). Cross-keyboard conflicts are checked automatically."
            if is_en else "点击任意动作按钮后再按键盘按键即可改键（Esc 取消）。系统自动检测键盘1与键盘2是否撞键。"
        )
    )

    def _cur_kb_dict() -> dict[str, str]:
        return work_kb1 if kb_prof_var.get() == 0 else work_kb2

    def _other_kb_dict() -> dict[str, str]:
        return work_kb2 if kb_prof_var.get() == 0 else work_kb1

    def _refresh_kb_grid() -> None:
        pidx = kb_prof_var.get()
        cur_d = _cur_kb_dict()
        oth_d = _other_kb_dict()
        oth_vals = {v.lower() for v in oth_d.values() if v}
        for i, b in kb_prof_btns.items():
            if i == pidx:
                b.configure(bg=ACCENT, fg="white")
            else:
                b.configure(bg=CARD2, fg=MUTED)
        for sk, b in kb_btn_widgets.items():
            if kb_listen["act"] == sk and kb_listen["profile"] == pidx:
                b.configure(text=("Press key..." if is_en else "请按键..."), bg="#78350f", fg="#fde68a")
            else:
                tok = cur_d.get(sk, "")
                is_cross_dup = bool(tok and tok.lower() in oth_vals)
                b.configure(
                    text=("⚠ " if is_cross_dup else "") + format_kb_token(tok),
                    bg="#3f2b14" if is_cross_dup else CARD2,
                    fg="#fbbf24" if is_cross_dup else FG,
                )

    def _switch_kb_prof(pidx: int) -> None:
        kb_prof_var.set(pidx)
        kb_listen["act"] = None
        _refresh_kb_grid()

    for pidx, zt, et in (
        (0, "⌨ 键盘 1（主键盘 / 1P 默认）", "⌨ Keyboard 1 (Primary)"),
        (1, "⌨ 键盘 2（副键盘 / 同机双人右侧）", "⌨ Keyboard 2 (Secondary)"),
    ):
        b = tk.Button(
            kb_top,
            text=(et if is_en else zt),
            font=FONT_BOLD,
            bg=CARD2,
            fg=MUTED,
            relief="flat",
            padx=12,
            pady=5,
            cursor="hand2",
            command=lambda i=pidx: _switch_kb_prof(i),
        )
        b.pack(side="left", padx=(0, 8))
        kb_prof_btns[pidx] = b

    kb_hint_lbl = tk.Label(tab_kb, textvariable=kb_hint_var, font=FONT_SMALL, bg=CARD2, fg=MUTED, padx=10, pady=5, anchor="w")
    kb_hint_lbl.pack(fill="x", pady=(0, 8))

    kb_grid = tk.Frame(tab_kb, bg=CARD, padx=14, pady=10, highlightbackground=BORDER, highlightthickness=1)
    kb_grid.pack(fill="x")

    act_w = 20 if is_en else 15
    for idx, (sk, _bk, cn_lbl) in enumerate(kb_actions):
        ri = idx // 2
        ci = (idx % 2) * 2
        dl = get_kb_action_label(sk, cn_lbl, lang)
        tk.Label(kb_grid, text=dl, font=FONT_SMALL, bg=CARD, fg=FG, width=act_w, anchor="w").grid(row=ri, column=ci, sticky="w", padx=(0, 6), pady=4)
        btn = tk.Button(
            kb_grid,
            text="",
            font=FONT_MONO,
            bg=CARD2,
            fg=FG,
            activebackground=ACCENT,
            activeforeground="white",
            relief="flat",
            width=14,
            pady=3,
            takefocus=0,
            cursor="hand2",
            command=lambda k=sk, lb=dl: (
                kb_listen.__setitem__("act", k),
                kb_listen.__setitem__("profile", kb_prof_var.get()),
                kb_hint_var.set(f"Press key for [{lb}] (Esc cancels)..." if is_en else f"请为「{lb}」按下键盘按键（按 Esc 取消）..."),
                kb_hint_lbl.configure(fg=GOLD),
                _refresh_kb_grid(),
            ),
        )
        btn.grid(row=ri, column=ci + 1, sticky="ew", padx=(0, 16 if ci == 0 else 0), pady=4)
        kb_btn_widgets[sk] = btn

    kb_presets_row = tk.Frame(tab_kb, bg=BG)
    kb_presets_row.pack(fill="x", pady=(8, 0))

    def _load_kb_preset(pdict: dict[str, str], name: str) -> None:
        d = _cur_kb_dict()
        d.clear()
        d.update(pdict)
        kb_listen["act"] = None
        _refresh_kb_grid()
        kb_hint_var.set(f"Loaded preset: {name}" if is_en else f"已填入预设：「{name}」")
        kb_hint_lbl.configure(fg=ACCENT_HI)

    for zt, et, pdict in (
        ("填入 WASD + JKL", "Preset: WASD + JKL", kb_preset_wasd),
        ("填入 方向键 + ZXC", "Preset: Arrows + ZXC", kb_preset_arrows),
        ("填入 方向键 + 小键盘", "Preset: Arrows + Numpad", KB2_PRESET_NUMPAD),
        ("填入 无小键盘右侧", "Preset: Arrows + TKL", KB2_PRESET_TKL),
    ):
        tk.Button(
            kb_presets_row,
            text=(et if is_en else zt),
            font=FONT_SMALL,
            bg="#243452",
            fg=FG,
            relief="flat",
            padx=9,
            pady=3,
            cursor="hand2",
            command=lambda pd=pdict, nm=(et if is_en else zt): _load_kb_preset(pd, nm),
        ).pack(side="left", padx=(0, 6))

    # ================= TAB 3: GAMEPAD LAYOUT (SHARED + PER-PAD OVERRIDE) ======
    pad_top = tk.Frame(tab_pad, bg=BG)
    pad_top.pack(fill="x", pady=(0, 8))
    tk.Label(
        pad_top,
        text=("Edit Layout For:" if is_en else "正在编辑方案："),
        font=FONT_BOLD,
        bg=BG,
        fg=FG,
    ).pack(side="left", padx=(0, 8))

    pad_scope_choices = [
        ("shared", "所有手柄共用默认（推荐，一次配好 4 个手柄通用）", "Shared Default (Applies to all 4 gamepads)"),
        ("0", "仅覆盖 · 手柄 #1", "Override Only · Pad #1"),
        ("1", "仅覆盖 · 手柄 #2", "Override Only · Pad #2"),
        ("2", "仅覆盖 · 手柄 #3", "Override Only · Pad #3"),
        ("3", "仅覆盖 · 手柄 #4", "Override Only · Pad #4"),
    ]
    scope_lbl_to_k = {(en if is_en else zh): k for k, zh, en in pad_scope_choices}
    scope_k_to_lbl = {k: (en if is_en else zh) for k, zh, en in pad_scope_choices}
    pad_scope_var = tk.StringVar(value=scope_k_to_lbl["shared"])
    cb_pad_scope = ttk.Combobox(
        pad_top,
        textvariable=pad_scope_var,
        values=[en if is_en else zh for _, zh, en in pad_scope_choices],
        state="readonly",
        width=42,
        font=FONT_SMALL,
        style="Dark.TCombobox",
    )
    cb_pad_scope.pack(side="left", padx=(0, 8))

    btn_clear_ov = tk.Button(
        pad_top,
        text=("Reset to Shared" if is_en else "恢复跟随共用方案"),
        font=FONT_SMALL,
        bg="#3b2638",
        fg="#f9a8d4",
        relief="flat",
        padx=8,
        pady=3,
        cursor="hand2",
    )

    pad_hint_var = tk.StringVar(
        value=(
            "Click any action, then press the button on your gamepad to bind (Esc cancels)."
            if is_en else "点击任意动作按钮后再按手柄上的目标按键即可完成改键（Esc 取消）。"
        )
    )
    pad_hint_lbl = tk.Label(tab_pad, textvariable=pad_hint_var, font=FONT_SMALL, bg=CARD2, fg=MUTED, padx=10, pady=5, anchor="w")
    pad_hint_lbl.pack(fill="x", pady=(0, 8))

    pad_grid = tk.Frame(tab_pad, bg=CARD, padx=14, pady=10, highlightbackground=BORDER, highlightthickness=1)
    pad_grid.pack(fill="x")
    pad_btn_widgets: dict[str, tk.Button] = {}

    def _cur_pad_map() -> dict[str, list[str]]:
        sc = scope_lbl_to_k.get(pad_scope_var.get(), "shared")
        if sc == "shared":
            return work_pad_def
        pi = int(sc)
        if pi in work_pad_ov:
            return work_pad_ov[pi]
        return work_pad_def

    def _refresh_pad_grid() -> None:
        sc = scope_lbl_to_k.get(pad_scope_var.get(), "shared")
        pad_listen["scope"] = sc
        is_ov = (sc != "shared") and (int(sc) in work_pad_ov)
        if sc != "shared" and is_ov:
            btn_clear_ov.pack(side="left")
        else:
            btn_clear_ov.pack_forget()
        pmap = _cur_pad_map()
        for sk, b in pad_btn_widgets.items():
            if pad_listen["act"] == sk:
                b.configure(text=("Press pad btn..." if is_en else "请按手柄键..."), bg="#78350f", fg="#fde68a")
            else:
                b.configure(text=format_pad_tokens(pmap.get(sk, []), lang), bg=CARD2, fg=FG)

    def _clear_pad_override() -> None:
        sc = scope_lbl_to_k.get(pad_scope_var.get(), "shared")
        if sc != "shared":
            work_pad_ov.pop(int(sc), None)
            pad_listen["act"] = None
            _refresh_pad_grid()
            pad_hint_var.set("Cleared override — now follows Shared Default." if is_en else "已清除单独覆盖，当前手柄跟随共用默认方案。")
            pad_hint_lbl.configure(fg=GREEN)

    btn_clear_ov.configure(command=_clear_pad_override)
    cb_pad_scope.bind("<<ComboboxSelected>>", lambda e: (e.widget.selection_clear(), pad_listen.__setitem__("act", None), _refresh_pad_grid()))

    for idx, (sk, _bk, cn_lbl) in enumerate(kb_actions):
        ri = idx // 2
        ci = (idx % 2) * 2
        dl = get_kb_action_label(sk, cn_lbl, lang)
        tk.Label(pad_grid, text=dl, font=FONT_SMALL, bg=CARD, fg=FG, width=act_w, anchor="w").grid(row=ri, column=ci, sticky="w", padx=(0, 6), pady=4)

        def _start_pad_listen(k=sk, lb=dl) -> None:
            pad_listen["act"] = k
            sc = scope_lbl_to_k.get(pad_scope_var.get(), "shared")
            # Snapshot currently held buttons so we trigger on a fresh press
            held: set[str] = set()
            for pi, info in live_pads.items():
                if sc == "shared" or str(pi) == sc:
                    held.update(info.get("pressed") or ())
            pad_listen["last_pressed"] = held
            pad_hint_var.set(f"Press gamepad button for [{lb}] (Esc cancels)..." if is_en else f"请在手柄上按下「{lb}」对应的按键（Esc 取消）...")
            pad_hint_lbl.configure(fg=GOLD)
            _refresh_pad_grid()

        btn = tk.Button(
            pad_grid,
            text="",
            font=FONT_SMALL,
            bg=CARD2,
            fg=FG,
            activebackground=ACCENT,
            activeforeground="white",
            relief="flat",
            width=20,
            pady=3,
            takefocus=0,
            cursor="hand2",
            command=_start_pad_listen,
        )
        btn.grid(row=ri, column=ci + 1, sticky="ew", padx=(0, 16 if ci == 0 else 0), pady=4)
        pad_btn_widgets[sk] = btn

    pad_presets_row = tk.Frame(tab_pad, bg=BG)
    pad_presets_row.pack(fill="x", pady=(8, 0))

    def _load_pad_preset(pdict: dict[str, list[str]], nm: str) -> None:
        sc = scope_lbl_to_k.get(pad_scope_var.get(), "shared")
        if sc == "shared":
            work_pad_def.clear()
            for k, v in pdict.items():
                work_pad_def[k] = list(v)
        else:
            work_pad_ov[int(sc)] = {k: list(v) for k, v in pdict.items()}
        pad_listen["act"] = None
        _refresh_pad_grid()
        pad_hint_var.set(f"Loaded preset: {nm}" if is_en else f"已填入预设：「{nm}」")
        pad_hint_lbl.configure(fg=ACCENT_HI)

    for zt, et, pdict in (
        ("标准 6 键格斗布局", "Standard 6-Button", pad_preset_default),
        ("扳机防反布局 (LT/RT)", "Trigger Dash/Lane (LT/RT)", pad_preset_triggers),
    ):
        tk.Button(
            pad_presets_row,
            text=(et if is_en else zt),
            font=FONT_SMALL,
            bg="#243452",
            fg=GOLD,
            relief="flat",
            padx=10,
            pady=3,
            cursor="hand2",
            command=lambda pd=pdict, nm=(et if is_en else zt): _load_pad_preset(pd, nm),
        ).pack(side="left", padx=(0, 8))

    # ================= KEYBOARD CAPTURE + LIVE 20Hz GAMEPAD POLLER ============
    def _on_key_press(event) -> str | None:
        is_esc = (event.keysym == "Escape" or getattr(event, "keycode", 0) == 0x1B)
        if is_esc:
            pair_listen["slot"] = None
            kb_listen["act"] = None
            pad_listen["act"] = None
            _refresh_pair_rows()
            _refresh_kb_grid()
            _refresh_pad_grid()
            return "break"

        if cur_tab["k"] == "pair" and pair_listen["slot"] is not None:
            mapped = tk_event_to_bizhawk(event)
            if not mapped:
                return "break"
            kb1_keys = {v.lower() for v in work_kb1.values() if v}
            kb2_keys = {v.lower() for v in work_kb2.values() if v}
            sl = pair_listen["slot"]
            if mapped.lower() in kb2_keys and mapped.lower() not in kb1_keys:
                _assign_device_to_slot(sl, "kb2")
                pair_hint_var.set(f"Bound Keyboard 2 to Seat {sl + 1}!" if is_en else f"已将「键盘 2」绑定到 {sl + 1}P！")
                pair_hint_lbl.configure(fg=GREEN)
            else:
                _assign_device_to_slot(sl, "kb1")
                pair_hint_var.set(f"Bound Keyboard 1 to Seat {sl + 1}!" if is_en else f"已将「键盘 1」绑定到 {sl + 1}P！")
                pair_hint_lbl.configure(fg=GREEN)
            return "break"

        if cur_tab["k"] == "kb" and kb_listen["act"] is not None:
            mapped = tk_event_to_bizhawk(event)
            if not mapped:
                return "break"
            act = kb_listen["act"]
            cur_d = _cur_kb_dict()
            oth_d = _other_kb_dict()
            cur_d[act] = mapped
            kb_listen["act"] = None
            _refresh_kb_grid()
            cross = [k for k, v in oth_d.items() if v and v.lower() == mapped.lower()]
            if cross:
                kb_hint_var.set(
                    f"⚠ Bound [{format_kb_token(mapped)}], but it conflicts with the other keyboard's [{cross[0]}]!"
                    if is_en else f"⚠ 已绑定 [{format_kb_token(mapped)}]，但与另一套键盘的「{cross[0]}」冲突，建议改换其它键！"
                )
                kb_hint_lbl.configure(fg="#fbbf24")
            else:
                kb_hint_var.set(
                    f"Bound [{format_kb_token(mapped)}] cleanly."
                    if is_en else f"已成功绑定为 [{format_kb_token(mapped)}]。"
                )
                kb_hint_lbl.configure(fg=GREEN)
            return "break"
        return None

    dlg.bind("<KeyPress>", _on_key_press)

    prev_conn_sig: dict[str, Any] = {"sig": None}

    def _poll_loop() -> None:
        if closed["v"] or not dlg.winfo_exists():
            return
        nonlocal live_pads
        live_pads = poller.poll_all(lang)

        conn_sig = tuple(live_pads[i]["connected"] for i in range(4))
        if conn_sig != prev_conn_sig["sig"]:
            prev_conn_sig["sig"] = conn_sig
            _refresh_pair_rows()

        # Update live 4-gamepad visual cards
        for pi in range(4):
            info = live_pads[pi]
            card, l_title, l_state = pad_cards[pi]
            pressed = info["pressed"]
            if info["connected"]:
                if pressed:
                    card.configure(bg="#133a27", highlightbackground=GREEN)
                    l_title.configure(bg="#133a27", fg="#86efac")
                    nice_btn = format_pad_tokens([normalize_pad_token_to_generic(pressed[0])], lang)
                    l_state.configure(bg="#133a27", fg="#ffffff", text=f"● {nice_btn}")
                else:
                    card.configure(bg="#16293d", highlightbackground=ACCENT)
                    l_title.configure(bg="#16293d", fg=ACCENT_HI)
                    l_state.configure(bg="#16293d", fg=GREEN, text=("● Connected" if is_en else "● 已连接（按键高亮）"))
            else:
                card.configure(bg=CARD, highlightbackground=BORDER)
                l_title.configure(bg=CARD, fg=MUTED)
                l_state.configure(bg=CARD, fg=MUTED, text=("○ Not connected" if is_en else "○ 未连接"))

        # Tab 1: "Press Any Button on Gamepad to Bind Seat"
        if cur_tab["k"] == "pair" and pair_listen["slot"] is not None:
            for pi in range(4):
                if live_pads[pi]["connected"] and live_pads[pi]["pressed"]:
                    sl = pair_listen["slot"]
                    _assign_device_to_slot(sl, f"pad{pi}")
                    pair_hint_var.set(
                        f"✔ Bound Pad #{pi + 1} to Seat {sl + 1}!"
                        if is_en else f"✔ 已识别并绑定：手柄 #{pi + 1} → {sl + 1}P！"
                    )
                    pair_hint_lbl.configure(fg=GREEN)
                    break

        # Tab 3: Gamepad button remapping capture
        if cur_tab["k"] == "pad" and pad_listen["act"] is not None:
            sc = pad_listen["scope"]
            cur_held: set[str] = set()
            fresh_tok: str | None = None
            for pi in range(4):
                if sc != "shared" and str(pi) != sc:
                    continue
                for tok in (live_pads[pi]["pressed"] or ()):
                    cur_held.add(tok)
                    if tok not in pad_listen["last_pressed"] and fresh_tok is None:
                        fresh_tok = tok
            pad_listen["last_pressed"] = cur_held
            if fresh_tok:
                act = pad_listen["act"]
                gen_tok = normalize_pad_token_to_generic(fresh_tok)
                if sc == "shared":
                    work_pad_def[act] = [gen_tok]
                else:
                    pi = int(sc)
                    if pi not in work_pad_ov:
                        work_pad_ov[pi] = {k: list(v) for k, v in work_pad_def.items()}
                    work_pad_ov[pi][act] = [gen_tok]
                pad_listen["act"] = None
                _refresh_pad_grid()
                pad_hint_var.set(
                    f"✔ Bound [{format_pad_tokens([gen_tok], lang)}]"
                    if is_en else f"✔ 已绑定手柄按键：[{format_pad_tokens([gen_tok], lang)}]"
                )
                pad_hint_lbl.configure(fg=GREEN)

        dlg.after(50, _poll_loop)

    # ================= TAB SWITCHING & FOOTER BUTTONS =========================
    def _switch_tab(tk_k: str) -> None:
        cur_tab["k"] = tk_k
        pair_listen["slot"] = None
        kb_listen["act"] = None
        pad_listen["act"] = None
        for k, fr in tab_frames.items():
            if k == tk_k:
                fr.pack(fill="both", expand=True)
            else:
                fr.pack_forget()
        for k, b in tab_btns.items():
            if k == tk_k:
                b.configure(bg=ACCENT, fg="white")
            else:
                b.configure(bg=CARD2, fg=MUTED)
        _refresh_pair_rows()
        _refresh_kb_grid()
        _refresh_pad_grid()

    for tk_k, zh_t, en_t in (
        ("pair", "🎮 席位配对与实时手柄", "🎮 Live Pairing & Pads"),
        ("kb",   "⌨ 双键盘改键 (KB1/KB2)", "⌨ Dual Keyboards"),
        ("pad",  "🕹 手柄按键布局", "🕹 Gamepad Layout"),
    ):
        b = tk.Button(
            tab_bar,
            text=(en_t if is_en else zh_t),
            font=FONT_BOLD,
            bg=CARD2,
            fg=MUTED,
            relief="flat",
            padx=14,
            pady=6,
            cursor="hand2",
            command=lambda k=tk_k: _switch_tab(k),
        )
        b.pack(side="left", padx=(0, 8))
        tab_btns[tk_k] = b

    foot = tk.Frame(dlg, bg=HDR_BG, padx=16, pady=10)
    foot.pack(fill="x", side="bottom")

    def _close() -> None:
        closed["v"] = True
        dlg.destroy()

    def _save_and_close() -> None:
        closed["v"] = True
        on_save(
            dict(work_kb1),
            dict(work_kb2),
            {k: list(v) for k, v in work_pad_def.items()},
            {pi: {k: list(v) for k, v in pm.items()} for pi, pm in work_pad_ov.items()},
            dict(work_seat_dev),
        )
        dlg.destroy()

    tk.Button(
        foot,
        text=("Cancel" if is_en else "取消"),
        font=FONT_BODY,
        bg="#2d3b54",
        fg=FG,
        relief="flat",
        padx=14,
        pady=5,
        cursor="hand2",
        command=_close,
    ).pack(side="right", padx=(8, 0))

    tk.Button(
        foot,
        text=("✔ Save & Apply" if is_en else "✔ 保存并生效"),
        font=FONT_BOLD,
        bg="#15803d",
        fg="white",
        activebackground="#16a34a",
        activeforeground="white",
        relief="flat",
        padx=18,
        pady=5,
        cursor="hand2",
        command=_save_and_close,
    ).pack(side="right")

    dlg.protocol("WM_DELETE_WINDOW", _close)
    _switch_tab(cur_tab["k"])
    dlg.after(60, _poll_loop)

    dlg.update_idletasks()
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    dw = min(max(780, dlg.winfo_reqwidth() + 28), sw - 80)
    dh = min(max(520, dlg.winfo_reqheight() + 24), sh - 100)
    dx = max(20, min(sw - dw - 20, root.winfo_x() + (root.winfo_width() - dw) // 2))
    dy = max(20, min(sh - dh - 40, root.winfo_y() + (root.winfo_height() - dh) // 2))
    dlg.geometry(f"{dw}x{dh}+{dx}+{dy}")
