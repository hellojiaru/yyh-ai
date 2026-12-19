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
from dataclasses import dataclass, field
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
    ("human",       "👤 人类玩家",                 "👤 Human Player",               "human",   "P"),
    ("v35_release", "👑 AI · V3.5 巅峰冠军 (推荐)", "👑 AI · V3.5 Champion (Rec.)", "ai",      "V3.5"),
    ("v22_master",  "🤖 AI · V3.0S 宗师",          "🤖 AI · V3.0S Master",          "ai",      "V3.0S"),
    ("v22_pro",     "🤖 AI · V3.0A 高手",          "🤖 AI · V3.0A Pro",             "ai",      "V3.0A"),
    ("v22_veteran", "🤖 AI · V3.0B 进阶",          "🤖 AI · V3.0B Veteran",         "ai",      "V3.0B"),
    ("v22_casual",  "🤖 AI · V3.0C 休闲",          "🤖 AI · V3.0C Casual",          "ai",      "V3.0C"),
    ("v50_crowd",   "🤖 AI · V1.5 1v3专精",        "🤖 AI · V1.5 1v3 Spec",         "ai",      "V1.5"),
    ("agile",       "🤖 AI · V1.6 未禁止冲B",       "🤖 AI · V1.6 No Dash-B Ban",    "ai",      "V1.6"),
    ("rom_super",   "💻 原版 PC · 最高难度",        "💻 ROM CPU · SUPER",            "rom_cpu", "CP"),
    ("rom_hard",    "💻 原版 PC · 困难",            "💻 ROM CPU · HARD",             "rom_cpu", "CP"),
    ("rom_normal",  "💻 原版 PC · 普通",            "💻 ROM CPU · NORMAL",           "rom_cpu", "CP"),
    ("rom_easy",    "💻 原版 PC · 简单",            "💻 ROM CPU · EASY",             "rom_cpu", "CP"),
)

BRAIN_INFO: dict[str, tuple[str, str, str, str]] = {
    k: (zh, en, kind, badge) for k, zh, en, kind, badge in BRAIN_CATALOG
}

# Retired intermediate AI keys auto-migrated cleanly to V3.5 Release Champion on saved settings load
LEGACY_UPGRADE_TO_V35: frozenset[str] = frozenset({
    "v70_release", "v69_apex", "v66a_apex", "v65_apex", "v71_apex", "v70_omni",
    "v62_pro", "v61_pro", "v60_pro",
    "v53_master", "v53_pro", "v53_veteran", "v53_casual",
})
LEGACY_UPGRADE_TO_V70 = LEGACY_UPGRADE_TO_V35  # backward-compat alias
LEGACY_UPGRADE_TO_V69 = LEGACY_UPGRADE_TO_V35  # backward-compat alias

BRAIN_DESC_PILL: dict[str, tuple[str, str]] = {
    "v35_release": ("新一代旗舰冠军 · 385/385防套路满分 · 全角色均衡", "Next-Gen Champion · 385/385 Anti-Cheese · All-Role"),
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
        ("p_vs_v35",  "👑 挑战 V3.5 巅峰AI", "👑 vs V3.5 Champ", ("human", "v35_release"),    ("auto", "auto")),
        ("p_vs_v24",  "🤖 挑战 V3.0 AI",     "🤖 vs V3.0 AI",   ("human", "v22_pro"),     ("auto", "auto")),
        ("p_vs_p",    "👥 本地双人对战",     "👥 Local 2P VS",  ("human", "human"),       ("auto", "auto")),
        ("p_vs_rom",  "💻 挑战原版最高PC",   "💻 vs ROM SUPER", ("human", "rom_super"),   ("auto", "auto")),
        ("ai_vs_ai",  "⚔ AI 巅峰内战",       "⚔ AI vs AI",      ("v35_release", "v22_master"), ("auto", "auto")),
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
        elif brain in LEGACY_UPGRADE_TO_V35:
            brain = "v35_release"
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
        3: SeatConfig(3, "random", "v35_release", "auto"),
    }


def brain_supports_style(brain: str) -> bool:
    return brain in (
        "v35_release",
        "v22_master", "v22_pro", "v22_veteran", "v22_casual", "agile",
    )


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
