# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Modular Data-Driven Motorola 68000 Skill & Custom Command Engine Compiler (v1.4).

Eliminates ALL hand-written 68000 assembly for creators & AI Agents!
Every one of the 7 special-move slots can freely choose:
  - Any of 9 distinct fighting-game skill archetypes (`behavior`):
      rush_slash, projectile_beam (1/2/3-way fan), air_volley, sky_pillar,
      blink_assault, fusion_heal, nova_burst (360° AoE), rising_upper (DP), super_barrage
  - Custom command motion (`cmd_motion`, 24 Treasure-native motions) & attack button (`cmd_button`)
  - Custom Spirit cost (`sp_cost` 0..200), low-HP desperation toggle (`require_low_hp`)
  - Custom damage (`damage` 0..80), authentic Treasure `hit_effect` & `box_scale`
  - Custom bound fighter animation (`anim_id`), custom bound FX sprite (`fx_sprite`), & Z80 voice (`voice_slot`)

Compiles strictly into verified free ROM space shared across JP 71CEAC6F & BR FE3FB8EE:
  - CMD_ENGINE_BASE = 0x002C1000 ( 4 KB: custom command detector + ground/air dispatchers + 7 entry stubs)
  - ENGINE_BASE     = 0x002C5000 (12 KB: unified State 0x21/0x22 modular 9-archetype runtime + sub-objects)
"""
from __future__ import annotations

import struct
from typing import Any

from .fx_builder import (
    FX_ANIM_BLINK_BOLT,
    FX_ANIM_CLAW_WAVE,
    FX_ANIM_CLONE_CAST,
    FX_ANIM_CLONE_DASH,
    FX_ANIM_DIAG,
    FX_ANIM_HEAL_PILLAR,
    FX_ANIM_IMPACT_BURST,
    FX_ANIM_PILLAR,
    FX_ANIM_PILLAR_VIS,
    FX_ANIM_SIGIL,
    FX_ANIM_SKILL_BASE,
    FX_SPEC_BY_KEY,
    HIT_EFFECT_PRESETS,
    BOX_SCALE_MULT,
)

# Free ROM layout shared across ALL verified official MD ROMs (Japan 71CEAC6F, Brazil FE3FB8EE, CN 3AFFA6CC):
# 0x002B8000..0x002FFFFF is 100% unused 0xFF padding in every official release (zero overlap!)
# For 2..4 concurrent Character Mods in volatile RAM, the ROM buffer dynamically expands to 4 MB (0x400000),
# placing Mod 1..3 in 0x300000..0x3BFFFF while all 4 Z80 32KB voice banks stay safely inside 0x2E0000..0x2FFFFF!
META_TABLE_ADDR = 0x002B8000       # 16 KB (0x2B8000..0x2BBFFF)
ANIM_TABLE_ADDR = 0x002BC000       # 12 KB (0x2BC000..0x2BEFFF)
HBOX_TABLE_ADDR = 0x002BF000       #  8 KB (0x2BF000..0x2C0FFF) — Editable Fighter Hitbox Table
CMD_ENGINE_BASE = 0x002C1000       #  4 KB (0x2C1000..0x2C1FFF) — Custom Special-Move Command Engine
FX_META_ADDR    = 0x002C2000       #  4 KB (0x2C2000..0x2C2FFF)
FX_ANIM_ADDR    = 0x002C3000       #  4 KB (0x2C3000..0x2C3FFF)
FX_HBOX_ADDR    = 0x002C4000       #  4 KB (0x2C4000..0x2C4FFF)
ENGINE_BASE     = 0x002C5000       # 12 KB (0x2C5000..0x2C7FFF) — Modular 9-Archetype 68000 Skill Engine
FX_BANK_ADDR    = 0x002C8000       # 64 KB (0x2C8000..0x2D7FFF)
DISPATCH_BASE   = 0x002D8000       #  4 KB (0x2D8000..0x2D8FFF) — Shared Multi-Mod State & FX Dispatcher
VOICE_BANK_ADDR = 0x002E0000       # 32 KB (0x2E0000..0x2E7FFF) — 32KB-aligned Z80 Bank 0x2E00


def get_mod_arena(mod_idx: int) -> dict[str, int]:
    """Return isolated ROM address arena for concurrent Mod `mod_idx` (0..3).
    `mod_idx == 0` uses the exact legacy 3MB addresses so single-Mod builds stay 100% 3MB-compatible.
    `mod_idx == 1..3` use 256KB arenas in the volatile 4MB expansion (`0x300000..0x3BFFFF`), while
    all 4 Z80 32KB voice banks (`0x2E0000`, `0x2E8000`, `0x2F0000`, `0x2F8000`) stay inside 3MB!
    """
    if mod_idx < 0 or mod_idx > 3:
        raise ValueError(f"Unsupported concurrent mod_idx={mod_idx} (max 4 simultaneous Mods: 0..3)")
    if mod_idx == 0:
        return {
            "meta": META_TABLE_ADDR,
            "anim": ANIM_TABLE_ADDR,
            "hbox": HBOX_TABLE_ADDR,
            "cmd": CMD_ENGINE_BASE,
            "fx_meta": FX_META_ADDR,
            "fx_anim": FX_ANIM_ADDR,
            "fx_hbox": FX_HBOX_ADDR,
            "engine": ENGINE_BASE,
            "fx_bank": FX_BANK_ADDR,
            "voice": VOICE_BANK_ADDR,
        }
    base = 0x00300000 + (mod_idx - 1) * 0x00040000
    return {
        "meta": base + 0x00000,
        "anim": base + 0x04000,
        "hbox": base + 0x07000,
        "cmd": base + 0x09000,
        "fx_meta": base + 0x0A000,
        "fx_anim": base + 0x0B000,
        "fx_hbox": base + 0x0C000,
        "engine": base + 0x0D000,
        "fx_bank": base + 0x10000,
        "voice": 0x002E0000 + mod_idx * 0x00008000,
    }

# Verified Treasure 68000 engine routines (Japan MD ROM CRC32 71CEAC6F & Brazil FE3FB8EE identical)
FN_FIGHTER_EXIT = 0x00015AFC
FN_TO_NEUTRAL   = 0x00018440
FN_RESET_ANIM   = 0x00019C1C
FN_SP_DEDUCT    = 0x00019C46
FN_FX_ANIM_TICK = 0x00019C96
FN_CMD_DIR_SEQ  = 0x0001E8D0
FN_CMD_BTN_MASH = 0x0001E972
FN_CMD_CHARGE   = 0x0001E9F4
FN_DRAW_SPRITE  = 0x0001EB40
FN_CHECK_COLLIDE = 0x000156F0
FN_OBJ_RENDER_RET = 0x00001580
FN_OBJ_DESTROY  = 0x00003556
FN_DASH_SPARK   = 0x00020202

# Verified Slot 4 (char_idx=3, char_id=0x0014) command parser & state-entry addresses (JP & BR identical)
ADDR_MOD_CMD_DETECT  = 0x000169C0
ADDR_MOD_CMD_GROUND  = 0x00016BF8
ADDR_MOD_CMD_AIR     = 0x00016CC2
ADDR_ENTER_ST21_TAIL = 0x00018F0C
ADDR_ENTER_ST17_TAIL = 0x00018F5C

FX_ANIM_ARROW = 2

# 9 Modular Fighting-Game Skill Archetypes
SKILL_BEHAVIOR_CATALOG: list[dict[str, Any]] = [
    {"id": "rush_slash",      "label": "⚔️ 突进连斩 / 冲锋波",      "allow_ground": True,  "allow_air": False, "desc": "高速前冲并发射独立斩击波与火花"},
    {"id": "projectile_beam", "label": "🔥 直线波 / 多发散射弹幕",  "allow_ground": True,  "allow_air": True,  "desc": "发射 1~3 发直线/双排/三向扇形气功波"},
    {"id": "air_volley",      "label": "☄️ 空中斜向弹雨",          "allow_ground": False, "allow_air": True,  "desc": "空中滞空齐射 1~3 发自定义角度斜弹"},
    {"id": "sky_pillar",      "label": "⚡ 定点落柱 / 召唤天雷",    "allow_ground": True,  "allow_air": True,  "desc": "锁敌或前方预警法阵后降下高伤光柱"},
    {"id": "blink_assault",   "label": "💨 瞬身绕背 + 分身夹击",    "allow_ground": True,  "allow_air": False, "desc": "原地留双幻影分身射箭，本体瞬移绕背"},
    {"id": "fusion_heal",     "label": "💚 聚气再生 / 融合爆气",    "allow_ground": True,  "allow_air": False, "desc": "双分身聚拢融合回血并震退周围敌人"},
    {"id": "nova_burst",      "label": "💥 周身范围爆破 (AoE)",     "allow_ground": True,  "allow_air": True,  "desc": "以自身为中心向前后双向爆裂冲击解围"},
    {"id": "rising_upper",    "label": "🐉 升龙对空斩 (DP)",        "allow_ground": True,  "allow_air": False, "desc": "腾空高速跃升斩击对空并安全回落"},
    {"id": "super_barrage",   "label": "★ 终极超杀 · 浮空齐射",    "allow_ground": True,  "allow_air": False, "desc": "浮空展开 3 分身扇射 + 3 连汇聚齐射"},
    {"id": "custom_script",   "label": "🧩 可编程 68000 原语脚本 (Skill-Forge)", "allow_ground": True, "allow_air": True, "desc": "由 Skill-Forge API / AI Agent 编排的硬核 68000 机制（灵光镜反冲、双发灵丸、当身、时停等）"},
]
SKILL_BEHAVIOR_BY_ID: dict[str, dict[str, Any]] = {b["id"]: b for b in SKILL_BEHAVIOR_CATALOG}

# Curated character animations safe to bind to special moves
SKILL_ANIM_CHOICES: list[dict[str, Any]] = [
    {"id": 160, "label": "#160 必杀·连打突进轻 (0xA0)"},
    {"id": 161, "label": "#161 必杀·连打突进快 (0xA1)"},
    {"id": 162, "label": "#162 必杀·派生重击 (0xA2)"},
    {"id": 164, "label": "#164 必杀·蓄力发波 (0xA4)"},
    {"id": 165, "label": "#165 必杀·瞬身起手 (0xA5)"},
    {"id": 166, "label": "#166 必杀·举手召雷 (0xA6)"},
    {"id": 167, "label": "#167 必杀·融合聚气 (0xA7)"},
    {"id": 170, "label": "#170 超必杀·展开施法 (0xAA)"},
    {"id": 172, "label": "#172 空中·斜下齐射 (0xAC)"},
    {"id": 128, "label": "#128 普攻·站立轻拳 5B (0x80)"},
    {"id": 130, "label": "#130 普攻·站立重击 5A (0x82)"},
    {"id": 131, "label": "#131 普攻·前重踢/突进 →A (0x83)"},
    {"id": 134, "label": "#134 普攻·下重扫腿 2A (0x86)"},
    {"id": 148, "label": "#148 空中·飞踢 jA (0x94)"},
    {"id": 149, "label": "#149 空中·重击 jA (0x95)"},
]
VALID_SKILL_ANIM_IDS: set[int] = {x["id"] for x in SKILL_ANIM_CHOICES}

# Supported per-skill special-move command motions (100% native Treasure 1994 M68K command engine).
CMD_MOTION_CATALOG: list[dict[str, Any]] = [
    {"id": "236",       "label": "↓↘→ (236 波动)",        "short": "↓↘→",     "kind": "dir_seq", "rom_addr": 0x01EAD9, "seq": [16, 0x02, 0x0A, 0x08, 0xFF],                   "allow_ground": True,  "allow_air": True,  "needs_button": True},
    {"id": "632",       "label": "→↘↓ (632 逆波动)",      "short": "→↘↓",     "kind": "dir_seq", "rom_addr": 0x01EADE, "seq": [16, 0x08, 0x0A, 0x02, 0xFF],                   "allow_ground": True,  "allow_air": True,  "needs_button": True},
    {"id": "22",        "label": "↓↓ (22 双下)",           "short": "↓↓",      "kind": "dir_seq", "rom_addr": 0x01EAB7, "seq": [8, 0x02, 0x00, 0x02, 0xFF],                    "allow_ground": True,  "allow_air": True,  "needs_button": True},
    {"id": "28",        "label": "↓↑ (28 下上)",           "short": "↓↑",      "kind": "dir_seq", "rom_addr": 0x01EA9C, "seq": [24, 0x02, 0x01, 0xFF],                         "allow_ground": True,  "allow_air": False, "needs_button": True},
    {"id": "88",        "label": "↑↑ (88 双上)",           "short": "↑↑",      "kind": "dir_seq", "rom_addr": 0x01EABC, "seq": [8, 0x01, 0x00, 0x01, 0xFF],                    "allow_ground": True,  "allow_air": False, "needs_button": True},
    {"id": "33",        "label": "↘↘ (33 双斜下)",         "short": "↘↘",      "kind": "dir_seq", "rom_addr": 0x01EAC1, "seq": [8, 0x0A, 0x00, 0x0A, 0xFF],                    "allow_ground": True,  "allow_air": True,  "needs_button": True},
    {"id": "626",       "label": "→↓→ (626 升龙)",         "short": "→↓→",     "kind": "dir_seq", "rom_addr": 0x01EB1D, "seq": [16, 0x08, 0x02, 0x08, 0xFF],                   "allow_ground": True,  "allow_air": True,  "needs_button": True},
    {"id": "262",       "label": "↓→↓ (262 下前下)",       "short": "↓→↓",     "kind": "dir_seq", "rom_addr": 0x01EB12, "seq": [16, 0x02, 0x08, 0x02, 0xFF],                   "allow_ground": True,  "allow_air": True,  "needs_button": True},
    {"id": "226",       "label": "↓↓→ (226 藏马/酎)",      "short": "↓↓→",     "kind": "dir_seq", "rom_addr": 0x01EB27, "seq": [16, 0x02, 0x00, 0x02, 0x08, 0xFF],             "allow_ground": True,  "allow_air": False, "needs_button": True},
    {"id": "622",       "label": "→↓↓ (622 前双下)",       "short": "→↓↓",     "kind": "dir_seq", "rom_addr": 0x01EB2D, "seq": [16, 0x08, 0x02, 0x00, 0x02, 0xFF],             "allow_ground": True,  "allow_air": False, "needs_button": True},
    {"id": "268",       "label": "↓→↑ (268 下前上)",       "short": "↓→↑",     "kind": "dir_seq", "rom_addr": 0x01EB33, "seq": [16, 0x02, 0x08, 0x01, 0xFF],                   "allow_ground": True,  "allow_air": False, "needs_button": True},
    {"id": "628",       "label": "→↓↑ (628 前下上)",       "short": "→↓↑",     "kind": "dir_seq", "rom_addr": 0x01EB22, "seq": [16, 0x08, 0x02, 0x01, 0xFF],                   "allow_ground": True,  "allow_air": False, "needs_button": True},
    {"id": "269",       "label": "↓→↗ (269 仙水超杀)",     "short": "↓→↗",     "kind": "dir_seq", "rom_addr": 0x01EACF, "seq": [16, 0x02, 0x08, 0x09, 0xFF],                   "allow_ground": True,  "allow_air": False, "needs_button": True},
    {"id": "2626",      "label": "↓→↓→ (2626 飞影超杀)",   "short": "↓→↓→",    "kind": "dir_seq", "rom_addr": 0x01EB0C, "seq": [16, 0x02, 0x08, 0x02, 0x08, 0xFF],             "allow_ground": True,  "allow_air": False, "needs_button": True},
    {"id": "6262",      "label": "→↓→↓ (6262 户愚吕超杀)", "short": "→↓→↓",    "kind": "dir_seq", "rom_addr": 0x01EB17, "seq": [16, 0x08, 0x02, 0x08, 0x02, 0xFF],             "allow_ground": True,  "allow_air": False, "needs_button": True},
    {"id": "236236",    "label": "↓↘→↓↘→ (236236 真空波)", "short": "↓↘→↓↘→",  "kind": "dir_seq", "rom_addr": 0x01EAE3, "seq": [16, 0x02, 0x0A, 0x08, 0x02, 0x0A, 0x08, 0xFF], "allow_ground": True,  "allow_air": False, "needs_button": True},
    {"id": "ab",        "label": "A+B (同时按)",           "short": "A+B",     "kind": "ab",      "rom_addr": 0x01EB00, "seq": [8, 0x00, 0x50, 0xFF],                          "allow_ground": True,  "allow_air": True,  "needs_button": False},
    {"id": "mash",      "label": "连按 (百裂拳连打)",       "short": "连按",     "kind": "mash",    "rom_addr": None,     "seq": [],                                             "allow_ground": True,  "allow_air": False, "needs_button": True},
    {"id": "charge_28", "label": "蓄力 [↓]↑ (0.5s)",       "short": "[↓]↑",    "kind": "charge",  "rom_addr": None,     "seq": [16, 30, 1, 0],                                 "allow_ground": True,  "allow_air": False, "needs_button": True},
    # Air-only directional motions (in midair there is no manual turn-around)
    {"id": "214",       "label": "↓↙← (214 空中反波动)",   "short": "↓↙←",     "kind": "dir_seq", "rom_addr": None,     "seq": [16, 0x02, 0x06, 0x04, 0xFF],                   "allow_ground": False, "allow_air": True,  "needs_button": True},
    {"id": "46",        "label": "←→ (46 空中后前)",       "short": "←→",      "kind": "dir_seq", "rom_addr": None,     "seq": [16, 0x04, 0x08, 0xFF],                         "allow_ground": False, "allow_air": True,  "needs_button": True},
    {"id": "64",        "label": "→← (64 空中前后)",       "short": "→←",      "kind": "dir_seq", "rom_addr": None,     "seq": [16, 0x08, 0x04, 0xFF],                         "allow_ground": False, "allow_air": True,  "needs_button": True},
    {"id": "426",       "label": "←↓→ (426 空中半圈前)",   "short": "←↓→",     "kind": "dir_seq", "rom_addr": None,     "seq": [16, 0x04, 0x02, 0x08, 0xFF],                   "allow_ground": False, "allow_air": True,  "needs_button": True},
    {"id": "624",       "label": "→↓← (624 空中半圈后)",   "short": "→↓←",     "kind": "dir_seq", "rom_addr": None,     "seq": [16, 0x08, 0x02, 0x04, 0xFF],                   "allow_ground": False, "allow_air": True,  "needs_button": True},
]
CMD_MOTION_BY_ID: dict[str, dict[str, Any]] = {m["id"]: m for m in CMD_MOTION_CATALOG}

CMD_BUTTON_CATALOG: list[dict[str, str]] = [
    {"id": "B",     "label": "B (轻攻)"},
    {"id": "A",     "label": "A (重攻)"},
    {"id": "A/B",   "label": "A 或 B (轻重皆可)"},
    {"id": "A/B/C", "label": "A / B / C (任意攻击或防御键)"},
    {"id": "C",     "label": "C (防御键)"},
]
CMD_BUTTON_BY_ID: dict[str, dict[str, str]] = {b["id"]: b for b in CMD_BUTTON_CATALOG}

SKILL_ORDER: tuple[str, ...] = (
    "rush_combo",
    "ground_projectile",
    "air_barrage",
    "sky_strike",
    "blink_clones",
    "fusion_heal",
    "super_storm",
)

SKILL_DISPLAY_TITLES: dict[str, str] = {
    "rush_combo": "技能①",
    "ground_projectile": "技能②",
    "air_barrage": "技能③ (空中)",
    "sky_strike": "技能④",
    "blink_clones": "技能⑤",
    "fusion_heal": "技能⑥",
    "super_storm": "技能⑦ (超杀)",
}


def default_skills_config() -> dict[str, Any]:
    """Default modular 7-skill configuration (100% backward-compatible with v1.3 projects)."""
    return {
        "rush_combo": {
            "enabled": True,
            "name": "疾风连击拳",
            "behavior": "rush_slash",
            "cmd_motion": "mash",
            "cmd_button": "A/B",
            "input": "连按 A / B",
            "sp_cost": 12,
            "require_low_hp": False,
            "damage": 6,
            "hit_effect": "light",
            "box_scale": "normal",
            "anim_id": 160,
            "fx_sprite": "slash_wave",
            "voice_slot": 4,
            "dash_speed": 3.25,
            "spawn_wave": True,
            "wave_speed": 5.25,
            "wave_damage": 6,
            "sparks": True,
            # Defaults for other switchable behaviors
            "shot_count": 1, "proj_speed": 6.25, "spread_vy": 1.75, "muzzle_flash": True, "startup_ticks": 1,
            "track_enemy": True, "fixed_offset_x": 96, "warning_frames": 10, "antenna_flash": True,
            "teleport_behind_dist": 52, "spawn_clones": True, "clone1_delay": 14, "clone2_delay": 17, "arrow_speed": 7.0,
            "heal_hp": 26, "spirit_cost": 24, "clone_merge_dist": 72,
            "burst_radius": 38, "rise_vy": 4.0, "forward_vx": 2.5,
            "levitate_height": 24, "wave1_clones": True, "wave2_volley": True, "volley_speed": 7.25,
        },
        "ground_projectile": {
            "enabled": True,
            "name": "高速气功矢",
            "behavior": "projectile_beam",
            "cmd_motion": "236",
            "cmd_button": "B",
            "input": "↓↘→ + B",
            "sp_cost": 4,
            "require_low_hp": False,
            "damage": 14,
            "hit_effect": "heavy",
            "box_scale": "normal",
            "anim_id": 164,
            "fx_sprite": "proj_orb",
            "voice_slot": 2,
            "speed_mode": "1.5x",
            "shot_count": 1,
            "proj_speed": 6.25,
            "spread_vy": 1.75,
            "muzzle_flash": True,
            "startup_ticks": 1,
            "dash_speed": 3.25, "spawn_wave": True, "wave_speed": 5.25, "sparks": True,
            "track_enemy": True, "fixed_offset_x": 96, "warning_frames": 10, "antenna_flash": True,
            "teleport_behind_dist": 52, "spawn_clones": True, "clone1_delay": 14, "clone2_delay": 17, "arrow_speed": 7.0,
            "heal_hp": 26, "spirit_cost": 24, "clone_merge_dist": 72,
            "burst_radius": 38, "rise_vy": 4.0, "forward_vx": 2.5,
            "levitate_height": 24, "wave1_clones": True, "wave2_volley": True, "volley_speed": 7.25,
        },
        "air_barrage": {
            "enabled": True,
            "name": "空中斜下弹雨",
            "behavior": "air_volley",
            "cmd_motion": "236",
            "cmd_button": "A/B",
            "input": "空中 ↓↘→ + A/B",
            "sp_cost": 24,
            "require_low_hp": False,
            "damage": 12,
            "hit_effect": "heavy",
            "box_scale": "normal",
            "anim_id": 172,
            "fx_sprite": "diag_bolt",
            "voice_slot": 2,
            "bolt_count": 3,
            "bolt1_vx": 5.5, "bolt1_vy": 4.25,
            "bolt2_vx": 4.25, "bolt2_vy": 4.75,
            "bolt3_vx": 3.0, "bolt3_vy": 5.25,
            "bolt_damage": 12,
            "shot_count": 2, "proj_speed": 6.0, "spread_vy": 1.75, "muzzle_flash": True,
            "track_enemy": True, "fixed_offset_x": 80, "warning_frames": 8, "antenna_flash": False,
            "burst_radius": 36, "wave_speed": 2.75,
        },
        "sky_strike": {
            "enabled": True,
            "name": "苍穹光柱坠击",
            "behavior": "sky_pillar",
            "cmd_motion": "22",
            "cmd_button": "B",
            "input": "↓↓ + B",
            "sp_cost": 32,
            "require_low_hp": False,
            "damage": 18,
            "hit_effect": "knockdown",
            "box_scale": "normal",
            "anim_id": 166,
            "fx_sprite": "sky_pillar",
            "voice_slot": 3,
            "track_enemy": True,
            "fixed_offset_x": 96,
            "warning_frames": 10,
            "pillar_damage": 18,
            "antenna_flash": True,
            "dash_speed": 3.25, "spawn_wave": True, "wave_speed": 5.25, "sparks": True,
            "shot_count": 1, "proj_speed": 6.25, "spread_vy": 1.75, "muzzle_flash": True, "startup_ticks": 1,
            "teleport_behind_dist": 52, "spawn_clones": True, "clone1_delay": 14, "clone2_delay": 17, "arrow_speed": 7.0,
            "heal_hp": 26, "spirit_cost": 24, "clone_merge_dist": 72,
            "burst_radius": 38, "rise_vy": 4.0, "forward_vx": 2.5,
            "levitate_height": 24, "wave1_clones": True, "wave2_volley": True, "volley_speed": 7.25,
        },
        "blink_clones": {
            "enabled": True,
            "name": "残影瞬身阵",
            "behavior": "blink_assault",
            "cmd_motion": "236",
            "cmd_button": "A",
            "input": "↓↘→ + A",
            "sp_cost": 4,
            "require_low_hp": False,
            "damage": 12,
            "hit_effect": "heavy",
            "box_scale": "normal",
            "anim_id": 165,
            "fx_sprite": "diag_bolt",
            "voice_slot": 5,
            "teleport_behind_dist": 52,
            "spawn_clones": True,
            "clone1_delay": 14,
            "clone2_delay": 17,
            "arrow_speed": 7.0,
            "dash_speed": 3.25, "spawn_wave": True, "wave_speed": 5.25, "sparks": True,
            "shot_count": 1, "proj_speed": 6.25, "spread_vy": 1.75, "muzzle_flash": True, "startup_ticks": 1,
            "track_enemy": True, "fixed_offset_x": 96, "warning_frames": 10, "antenna_flash": True,
            "heal_hp": 26, "spirit_cost": 24, "clone_merge_dist": 72,
            "burst_radius": 38, "rise_vy": 4.0, "forward_vx": 2.5,
            "levitate_height": 24, "wave1_clones": True, "wave2_volley": True, "volley_speed": 7.25,
        },
        "fusion_heal": {
            "enabled": True,
            "name": "归元合体·再生",
            "behavior": "fusion_heal",
            "cmd_motion": "22",
            "cmd_button": "A",
            "input": "↓↓ + A",
            "sp_cost": 32,
            "require_low_hp": False,
            "damage": 10,
            "hit_effect": "knockdown",
            "box_scale": "normal",
            "anim_id": 167,
            "fx_sprite": "heal_pillar",
            "voice_slot": 7,
            "heal_hp": 26,
            "spirit_cost": 24,
            "clone_merge_dist": 72,
            "burst_damage": 10,
            "dash_speed": 3.25, "spawn_wave": True, "wave_speed": 5.25, "sparks": True,
            "shot_count": 1, "proj_speed": 6.25, "spread_vy": 1.75, "muzzle_flash": True, "startup_ticks": 1,
            "track_enemy": True, "fixed_offset_x": 96, "warning_frames": 10, "antenna_flash": True,
            "teleport_behind_dist": 52, "spawn_clones": True, "clone1_delay": 14, "clone2_delay": 17, "arrow_speed": 7.0,
            "burst_radius": 38, "rise_vy": 4.0, "forward_vx": 2.5,
            "levitate_height": 24, "wave1_clones": True, "wave2_volley": True, "volley_speed": 7.25,
        },
        "super_storm": {
            "enabled": True,
            "name": "★ 极光风暴阵",
            "behavior": "super_barrage",
            "cmd_motion": "626",
            "cmd_button": "A",
            "input": "→↓→ + A (满气/残血)",
            "sp_cost": 200,
            "require_low_hp": True,
            "damage": 14,
            "hit_effect": "knockdown",
            "box_scale": "large",
            "anim_id": 170,
            "fx_sprite": "diag_bolt",
            "voice_slot": 6,
            "levitate_height": 24,
            "wave1_clones": True,
            "wave2_volley": True,
            "volley_speed": 7.25,
            "dash_speed": 3.25, "spawn_wave": True, "wave_speed": 5.25, "sparks": True,
            "shot_count": 3, "proj_speed": 7.0, "spread_vy": 1.75, "muzzle_flash": True, "startup_ticks": 1,
            "track_enemy": True, "fixed_offset_x": 96, "warning_frames": 10, "antenna_flash": True,
            "teleport_behind_dist": 52, "spawn_clones": True, "clone1_delay": 14, "clone2_delay": 17, "arrow_speed": 7.0,
            "heal_hp": 26, "spirit_cost": 24, "clone_merge_dist": 72,
            "burst_radius": 44, "rise_vy": 4.5, "forward_vx": 2.75,
        },
    }


def format_skill_input(
    skill_key: str,
    cmd_motion: str,
    cmd_button: str,
    *,
    require_low_hp: bool = False,
    require_absorbed_dragon: bool = False,
) -> str:
    """Format a human-readable command notation from (skill_key, cmd_motion, cmd_button)."""
    meta = CMD_MOTION_BY_ID.get(cmd_motion) or CMD_MOTION_BY_ID["236"]
    prefix = "空中 " if skill_key == "air_barrage" else ""
    if require_absorbed_dragon:
        suffix = " (黑龙吸收·第二形态无视灵能)"
    elif require_low_hp:
        suffix = " (残血)"
    else:
        suffix = ""
    if meta["kind"] == "ab":
        core = "A+B 同时按"
    elif meta["kind"] == "mash":
        btn_txt = "A / B" if cmd_button == "A/B" else ("A / B / C" if cmd_button == "A/B/C" else cmd_button)
        core = f"连按 {btn_txt}"
    else:
        core = f"{meta['short']} + {cmd_button}"
    return f"{prefix}{core}{suffix}"


def normalize_skills_commands(skills: dict[str, Any] | None) -> dict[str, Any]:
    """Normalize `skills` with valid modular behavior, commands, SP/damage/hit/FX/anim bindings & legacy migration."""
    out = default_skills_config()
    defaults = default_skills_config()
    if isinstance(skills, dict):
        for k, v in skills.items():
            if k in out and isinstance(v, dict):
                out[k].update(v)
                # Graceful migration of legacy v1.3 damage/speed keys if caller updated only legacy keys
                if "damage" not in v:
                    for lk in ("wave_damage", "bolt_damage", "pillar_damage", "burst_damage"):
                        if lk in v:
                            out[k]["damage"] = v[lk]
                            break
                if k == "ground_projectile" and "proj_speed" not in v and "speed_mode" in v:
                    out[k]["proj_speed"] = {"1.0x": 4.5, "1.5x": 6.25, "2.0x": 8.0}.get(str(v["speed_mode"]), 6.25)

    for k in SKILL_ORDER:
        sk = out[k]
        dsk = defaults[k]
        is_air = (k == "air_barrage")

        beh = str(sk.get("behavior") or dsk["behavior"]).strip()
        if beh not in SKILL_BEHAVIOR_BY_ID:
            beh = dsk["behavior"]
        if is_air and not SKILL_BEHAVIOR_BY_ID[beh]["allow_air"]:
            beh = dsk["behavior"]
        elif (not is_air) and not SKILL_BEHAVIOR_BY_ID[beh]["allow_ground"]:
            beh = dsk["behavior"]
        sk["behavior"] = beh
        if beh == "custom_script":
            from .skill_forge import validate_and_normalize_skill_script
            sk["script"] = validate_and_normalize_skill_script(sk.get("script"))

        mot = str(sk.get("cmd_motion") or dsk["cmd_motion"]).strip()
        if mot not in CMD_MOTION_BY_ID:
            mot = dsk["cmd_motion"]
        if is_air and not CMD_MOTION_BY_ID[mot]["allow_air"]:
            mot = dsk["cmd_motion"]
        elif (not is_air) and not CMD_MOTION_BY_ID[mot]["allow_ground"]:
            mot = dsk["cmd_motion"]
        btn = str(sk.get("cmd_button") or dsk["cmd_button"]).strip().upper()
        if btn == "A+B":
            btn = "A/B"
        if btn not in CMD_BUTTON_BY_ID:
            btn = dsk["cmd_button"]
        if CMD_MOTION_BY_ID[mot]["kind"] == "ab":
            btn = "A/B"
        elif CMD_MOTION_BY_ID[mot]["kind"] == "mash" and btn == "C":
            btn = "B"
        sk["cmd_motion"] = mot
        sk["cmd_button"] = btn

        sk["sp_cost"] = max(0, min(200, int(sk.get("sp_cost", dsk["sp_cost"]))))
        sk["require_low_hp"] = bool(sk.get("require_low_hp", dsk["require_low_hp"]))
        if sk.get("require_absorbed_dragon"):
            sk["require_absorbed_dragon"] = True
        elif "require_absorbed_dragon" in sk:
            sk["require_absorbed_dragon"] = False
        sk["damage"] = max(0, min(80, int(sk.get("damage", dsk["damage"]))))
        he = str(sk.get("hit_effect") or dsk["hit_effect"])
        sk["hit_effect"] = he if he in HIT_EFFECT_PRESETS else dsk["hit_effect"]
        bs = str(sk.get("box_scale") or dsk["box_scale"])
        sk["box_scale"] = bs if bs in BOX_SCALE_MULT else dsk["box_scale"]

        aid = int(sk.get("anim_id", dsk["anim_id"]))
        sk["anim_id"] = aid if (0 <= aid <= 190) else dsk["anim_id"]
        fxk = str(sk.get("fx_sprite") or dsk["fx_sprite"])
        sk["fx_sprite"] = fxk if fxk in FX_SPEC_BY_KEY else dsk["fx_sprite"]
        sk["voice_slot"] = max(0, min(7, int(sk.get("voice_slot", dsk["voice_slot"]))))

        # Keep legacy damage mirror fields in sync for any older scripts
        if k == "rush_combo":
            sk["wave_damage"] = sk["damage"]
        elif k == "air_barrage":
            sk["bolt_damage"] = sk["damage"]
        elif k == "sky_strike":
            sk["pillar_damage"] = sk["damage"]
        elif k == "fusion_heal":
            sk["burst_damage"] = sk["damage"]

        sk["input"] = format_skill_input(
            k,
            mot,
            btn,
            require_low_hp=sk["require_low_hp"],
            require_absorbed_dragon=bool(sk.get("require_absorbed_dragon", False)),
        )
    return out


def _btn_set(cmd_motion: str, cmd_button: str) -> set[str]:
    if cmd_motion == "ab":
        return {"AB"}
    if cmd_button == "A/B":
        return {"A", "B"}
    if cmd_button == "A/B/C":
        return {"A", "B", "C"}
    return {cmd_button}


def detect_skill_command_conflicts(skills: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Detect enabled ground skills that share an overlapping (cmd_motion, cmd_button) trigger."""
    cfg = normalize_skills_commands(skills)
    ground_keys = [k for k in SKILL_ORDER if k != "air_barrage" and cfg[k].get("enabled", True)]
    conflicts: list[dict[str, Any]] = []
    for i in range(len(ground_keys)):
        k1 = ground_keys[i]
        m1, b1 = cfg[k1]["cmd_motion"], cfg[k1]["cmd_button"]
        s1 = _btn_set(m1, b1)
        for j in range(i + 1, len(ground_keys)):
            k2 = ground_keys[j]
            m2, b2 = cfg[k2]["cmd_motion"], cfg[k2]["cmd_button"]
            if m1 != m2:
                continue
            overlap = sorted(s1 & _btn_set(m2, b2))
            if not overlap:
                continue
            is_desp = bool(cfg[k1].get("require_low_hp") or cfg[k2].get("require_low_hp"))
            n1 = cfg[k1].get("name") or SKILL_DISPLAY_TITLES.get(k1, k1)
            n2 = cfg[k2].get("name") or SKILL_DISPLAY_TITLES.get(k2, k2)
            if is_desp:
                msg = f"搓招重叠提示：「{n1}」与「{n2}」共用 {m1}+{'/'.join(overlap)}（残血满气时优先释放超必杀，常态触发普通必杀）"
            else:
                msg = f"搓招冲突：「{n1}」与「{n2}」均绑定为 {m1}+{'/'.join(overlap)}，建议修改其中一项的搓招或按键"
            conflicts.append({
                "skill_a": k1,
                "skill_b": k2,
                "motion": m1,
                "overlap_buttons": overlap,
                "severity": "info" if is_desp else "warning",
                "message": msg,
            })
    return conflicts


def _f1616(val: float) -> int:
    """Convert float px/frame to signed 16.16 fixed-point uint32."""
    clamped = max(-16.0, min(16.0, float(val)))
    return int(round(clamped * 65536.0)) & 0xFFFFFFFF


class M68KAsm:
    """Minimal, self-contained symbolic Motorola 68000 big-endian assembler."""

    def __init__(self, base: int) -> None:
        self.base = base
        self.buf = bytearray()
        self.labels: dict[str, int] = {}
        self.fixups: list[tuple[int, str, str]] = []
        self._movem_stack: list[tuple[int, int]] = []  # (pc, popcount) for static balance diagnostics

    @property
    def pc(self) -> int:
        return self.base + len(self.buf)

    def label(self, name: str) -> None:
        assert name not in self.labels, f"Duplicate label {name}"
        self.labels[name] = self.pc

    def emit(self, *words: int) -> None:
        for w in words:
            self.buf.extend(struct.pack(">H", w & 0xFFFF))

    def emit_l(self, val: int) -> None:
        self.buf.extend(struct.pack(">I", val & 0xFFFFFFFF))

    def emit_hex(self, h: str) -> None:
        self.buf.extend(bytes.fromhex(h))

    def _branch(self, op_hi: int, target: str) -> None:
        self.emit(op_hi)
        pos = len(self.buf)
        self.emit(0)
        self.fixups.append((pos, "rel16", target))

    def bra(self, target: str) -> None: self._branch(0x6000, target)
    def bsr(self, target: str) -> None: self._branch(0x6100, target)
    def bcc(self, target: str) -> None: self._branch(0x6400, target)
    def bcs(self, target: str) -> None: self._branch(0x6500, target)
    def bne(self, target: str) -> None: self._branch(0x6600, target)
    def beq(self, target: str) -> None: self._branch(0x6700, target)
    def bge(self, target: str) -> None: self._branch(0x6C00, target)
    def blt(self, target: str) -> None: self._branch(0x6D00, target)
    def bgt(self, target: str) -> None: self._branch(0x6E00, target)
    def ble(self, target: str) -> None: self._branch(0x6F00, target)
    def bmi(self, target: str) -> None: self._branch(0x6B00, target)

    def jmp_abs(self, addr: int) -> None:
        self.emit(0x4EF9)
        self.emit_l(addr)

    def jsr_abs(self, addr: int) -> None:
        self.emit(0x4EB9)
        self.emit_l(addr)

    def jmp_lbl(self, target: str) -> None:
        self.emit(0x4EF9)
        pos = len(self.buf)
        self.emit_l(0)
        self.fixups.append((pos, "abs32", target))

    def movea_l_imm(self, areg: int, val: int) -> None:
        self.emit(0x207C | ((areg & 7) << 9))
        self.emit_l(val)

    def movea_l_lbl(self, areg: int, target: str) -> None:
        self.emit(0x207C | ((areg & 7) << 9))
        pos = len(self.buf)
        self.emit_l(0)
        self.fixups.append((pos, "abs32", target))

    def btst_b_a5(self, bit: int, disp: int) -> None:
        self.emit(0x082D, bit & 0xFF, disp & 0xFFFF)

    def emit_bytes(self, data: bytes) -> None:
        self.buf.extend(data)

    def align_even(self) -> None:
        if len(self.buf) & 1:
            self.buf.append(0x00)

    def move_l_lbl_to_d(self, target: str, dreg: int) -> None:
        self.emit(0x203C | (dreg << 9))
        pos = len(self.buf)
        self.emit_l(0)
        self.fixups.append((pos, "abs32", target))

    def move_l_imm_d(self, val: int, dreg: int) -> None:
        self.emit(0x203C | (dreg << 9))
        self.emit_l(val)

    def move_w_imm_d(self, val: int, dreg: int) -> None:
        self.emit(0x303C | (dreg << 9), val & 0xFFFF)

    def rts(self) -> None: self.emit(0x4E75)
    def destroy_sub_obj(self) -> None:
        """Safe Treasure sub-object teardown macro: ALWAYS jumps to FN_OBJ_DESTROY (0x00003556).
        Never use `clr.w $04(a5)` directly inside a sub-object tick (causes +$40 pool traversal crash!)."""
        self.jmp_abs(FN_OBJ_DESTROY)
    def movem_save(self, mask: int) -> None:
        self._movem_stack.append((self.pc, bin(mask & 0xFFFF).count("1")))
        self.emit(0x48E7, mask)
    def movem_rest(self, mask: int) -> None:
        rc = bin(mask & 0xFFFF).count("1")
        if self._movem_stack:
            _, sc = self._movem_stack[-1]
            if sc == rc:
                self._movem_stack.pop()
        self.emit(0x4CDF, mask)
    def movem_diagnostics(self) -> list[str]:
        return [f"Unmatched movem_save at 0x{pc:06X} ({n} regs)" for pc, n in self._movem_stack]
    def cmpi_w_a5(self, imm: int, disp: int) -> None: self.emit(0x0C6D, imm & 0xFFFF, disp & 0xFFFF)
    def cmpi_b_a5(self, imm: int, disp: int) -> None: self.emit(0x0C2D, imm & 0xFF, disp & 0xFFFF)
    def move_b_imm_a5(self, imm: int, disp: int) -> None: self.emit(0x1B7C, imm & 0xFF, disp & 0xFFFF)
    def move_w_imm_a5(self, imm: int, disp: int) -> None: self.emit(0x3B7C, imm & 0xFFFF, disp & 0xFFFF)
    def move_l_imm_a5(self, imm: int, disp: int) -> None: self.emit(0x2B7C); self.emit_l(imm); self.emit(disp & 0xFFFF)
    def move_l_imm_a1(self, imm: int, disp: int) -> None: self.emit(0x237C); self.emit_l(imm); self.emit(disp & 0xFFFF)
    def move_w_imm_a1(self, imm: int, disp: int) -> None: self.emit(0x337C, imm & 0xFFFF, disp & 0xFFFF)
    def move_b_imm_a1(self, imm: int, disp: int) -> None: self.emit(0x137C, imm & 0xFF, disp & 0xFFFF)
    def clr_w_a5(self, disp: int) -> None: self.emit(0x426D, disp & 0xFFFF)
    def clr_l_a5(self, disp: int) -> None: self.emit(0x42AD, disp & 0xFFFF)
    def clr_b_a5(self, disp: int) -> None: self.emit(0x422D, disp & 0xFFFF)
    def clr_w_a1(self, disp: int) -> None: self.emit(0x4269, disp & 0xFFFF)
    def clr_l_a1(self, disp: int) -> None: self.emit(0x42A9, disp & 0xFFFF)
    def clr_b_a1(self, disp: int) -> None: self.emit(0x4229, disp & 0xFFFF)

    def link(self) -> tuple[bytes, dict[str, int]]:
        for pos, kind, lbl in self.fixups:
            assert lbl in self.labels, f"Unresolved label {lbl}"
            tgt = self.labels[lbl]
            if kind == "rel16":
                disp = tgt - (self.base + pos)
                assert -32768 <= disp <= 32767, f"Branch out of range to {lbl}: {disp}"
                struct.pack_into(">h", self.buf, pos, disp)
            elif kind == "abs32":
                struct.pack_into(">I", self.buf, pos, tgt)
        return bytes(self.buf), dict(self.labels)


def _fx_vram_hi(fx_key: str) -> int:
    """Select VRAM tile offset inside fighter's FX VRAM budget (0x0040 for large FX >16t, else 0x0070)."""
    spec = FX_SPEC_BY_KEY.get(fx_key, FX_SPEC_BY_KEY["proj_orb"])
    tiles = (spec["w"] // 8) * (spec["h"] // 8)
    return 0x0040 if tiles > 16 else 0x0070


def _emit_play_voice(a: M68KAsm, voice_slot: int, voice_codes: list[int] | None = None) -> None:
    idx = max(0, min(7, int(voice_slot)))
    if voice_codes is not None and idx < len(voice_codes):
        vcode = int(voice_codes[idx]) & 0xFF
    else:
        vcode = (0x06 + idx) & 0xFF
    a.emit(0x11FC, vcode, 0xA030)  # move.b #vcode, $a030.w


def _emit_skill_behavior_handler(
    a: M68KAsm,
    slot_idx: int,
    sk: dict[str, Any],
    *,
    is_air: bool,
    exit_lbl: str,
    anim_len: int = 8,
    voice_codes: list[int] | None = None,
) -> None:
    """Emit modular 68000 runtime handler for one skill slot (0..6) based on `sk['behavior']`."""
    uid = f"s{slot_idx}"
    beh = sk["behavior"]
    if beh == "custom_script":
        from .skill_forge import emit_custom_script_handler
        emit_custom_script_handler(
            a,
            slot_idx,
            sk,
            is_air=is_air,
            exit_lbl=exit_lbl,
            voice_codes=voice_codes,
        )
        return
    fx_anim = FX_ANIM_SKILL_BASE + slot_idx
    fx_key = sk.get("fx_sprite", "proj_orb")
    vhi = _fx_vram_hi(fx_key)
    vslot = int(sk.get("voice_slot", 2))
    max_f = max(1, min(6, anim_len - 1))
    f_fire = min(1, max_f)
    f_late = min(3, max_f)

    # ------------------------------------------------------------------
    # 1. RUSH_SLASH: forward dash + sparks + optional slash wave projectile
    # ------------------------------------------------------------------
    if beh == "rush_slash":
        a.cmpi_b_a5(0, 0x59)
        a.bne(f"{uid}_dash")
        a.cmpi_b_a5(0, 0x5B)
        a.bne(f"{uid}_dash")
        _emit_play_voice(a, vslot, voice_codes)

        a.label(f"{uid}_dash")
        a.movem_save(0xFFE0)
        dash_fx = _f1616(sk.get("dash_speed", 3.25))
        if dash_fx != 0:
            a.move_l_imm_d(dash_fx, 0)
            a.cmpi_b_a5(0, 0x61)
            a.beq(f"{uid}_addx")
            a.emit_hex("44 80")
            a.label(f"{uid}_addx")
            a.emit_hex("D1 AD 00 40 30 2D 00 40")
            a.bsr("clamp_x_d0")
            a.emit_hex("3B 40 00 40")
        if sk.get("spawn_wave", True):
            a.cmpi_b_a5(0, 0x5B)
            a.bne(f"{uid}_chksp")
            a.emit_hex("08 2D 00 00 00 59")  # odd keyframes (1, 3, 5...)
            a.beq(f"{uid}_chksp")
            a.emit_hex("4A 6D 01 04")
            a.bne(f"{uid}_chksp")
            a.emit_hex("34 2D 00 40 36 2D 00 9C 04 43 00 1C")
            a.move_l_imm_d(_f1616(sk.get("wave_speed", 5.25)), 4)
            a.cmpi_b_a5(0, 0x61)
            a.beq(f"{uid}_wr")
            a.emit_hex("44 84 04 42 00 18")
            a.bra(f"{uid}_wgo")
            a.label(f"{uid}_wr")
            a.emit_hex("06 42 00 18")
            a.label(f"{uid}_wgo")
            a.emit_hex("7A 00 7C 00 1C 2D 00 61 E1 4E")
            a.emit(0x0046, fx_anim & 0xFF)  # ori.w #fx_anim, d6
            a.move_l_imm_d((vhi << 16) | 0x0100, 0)
            a.move_l_lbl_to_d("sub_obj_once_fx", 1)
            a.emit_hex("7E 00")
            a.bsr("spawn_mod_obj")
        a.label(f"{uid}_chksp")
        if sk.get("sparks", True):
            a.emit_hex("10 2D 00 5B 02 40 00 03")
            a.bne(f"{uid}_done")
            a.jsr_abs(FN_DASH_SPARK)
        a.label(f"{uid}_done")
        a.movem_rest(0x07FF)
        a.bra(exit_lbl)
        return

    # ------------------------------------------------------------------
    # 2. PROJECTILE_BEAM: 1 / 2 / 3-way custom FX beam / spread volley!
    # ------------------------------------------------------------------
    if beh == "projectile_beam":
        a.cmpi_b_a5(0, 0x5B)
        a.bne(exit_lbl)
        a.cmpi_b_a5(0, 0x59)
        a.beq(f"{uid}_f0")
        a.cmpi_b_a5(f_fire, 0x59)
        a.beq(f"{uid}_fire")
        a.bra(exit_lbl)

        a.label(f"{uid}_f0")
        _emit_play_voice(a, vslot, voice_codes)
        if sk.get("muzzle_flash", True):
            a.movem_save(0xFFE0)
            a.emit_hex("34 2D 00 40")
            a.cmpi_b_a5(0, 0x61)
            a.beq(f"{uid}_mfr")
            a.emit_hex("04 42 00 18")
            a.bra(f"{uid}_mfgo")
            a.label(f"{uid}_mfr")
            a.emit_hex("06 42 00 18")
            a.label(f"{uid}_mfgo")
            a.emit_hex("36 2D 00 44" if is_air else "36 2D 00 9C")
            a.emit_hex("04 43 00 26 20 3C 00 70 03 00")
            a.move_l_lbl_to_d("sub_obj_once_fx", 1)
            a.emit_hex("78 00 7A 00")
            a.move_w_imm_d(FX_ANIM_IMPACT_BURST, 6)
            a.emit_hex("7E 00")
            a.bsr("spawn_mod_obj")
            a.movem_rest(0x07FF)
        if f_fire > 0:
            a.bra(exit_lbl)

        a.label(f"{uid}_fire")
        a.movem_save(0xFFE0)
        scnt = max(1, min(3, int(sk.get("shot_count", 1))))
        spd = max(1.5, min(12.0, float(sk.get("proj_speed", 6.25))))
        spvy = max(0.25, min(6.0, float(sk.get("spread_vy", 1.75))))
        if scnt == 1:
            shots = [(0x0100, spd, 0.0, 0x26)]
        elif scnt == 2:
            shots = [(0x0100, spd, 0.0, 0x32), (0x0200, spd * 0.92, 0.0, 0x1A)]
        else:
            shots = [
                (0x0100, spd, 0.0, 0x26),
                (0x0200, spd * 0.92, -spvy, 0x28),
                (0x0300, spd * 0.92, spvy, 0x24),
            ]
        for s_i, (slot_off, vx, vy, y_sub) in enumerate(shots):
            a.move_l_imm_d((vhi << 16) | slot_off, 0)
            a.move_l_lbl_to_d("sub_obj_diag_bolt", 1)
            a.emit_hex("34 2D 00 40")
            a.emit_hex("36 2D 00 44" if is_air else "36 2D 00 9C")
            a.emit(0x0443, y_sub)
            a.move_l_imm_d(_f1616(vx), 4)
            a.move_l_imm_d(_f1616(vy), 5)
            a.cmpi_b_a5(0, 0x61)
            a.beq(f"{uid}_sh{s_i}_r")
            a.emit_hex("44 84 04 42 00 16")
            a.bra(f"{uid}_sh{s_i}_go")
            a.label(f"{uid}_sh{s_i}_r")
            a.emit_hex("06 42 00 16")
            a.label(f"{uid}_sh{s_i}_go")
            a.emit_hex("7C 00 1C 2D 00 61 E1 4E")
            a.emit(0x0046, fx_anim & 0xFF)
            a.emit_hex("7E 00")
            a.bsr("spawn_mod_obj")
        a.movem_rest(0x07FF)
        a.bra(exit_lbl)
        return

    # ------------------------------------------------------------------
    # 3. AIR_VOLLEY: 1..3 angled diagonal bolts in midair
    # ------------------------------------------------------------------
    if beh == "air_volley":
        a.cmpi_b_a5(0, 0x59)
        a.bne(f"{uid}_chkf")
        a.cmpi_b_a5(0, 0x5B)
        a.bne(f"{uid}_chkf")
        _emit_play_voice(a, vslot, voice_codes)

        a.label(f"{uid}_chkf")
        fire_kf = min(3, max_f)
        a.cmpi_b_a5(fire_kf, 0x59)
        a.bne(exit_lbl)
        bc = max(1, min(3, int(sk.get("bolt_count", 3))))
        a.cmpi_b_a5(0, 0x5B)
        a.beq(f"{uid}_b1")
        if bc >= 2:
            a.cmpi_b_a5(3, 0x5B)
            a.beq(f"{uid}_b2")
        if bc >= 3:
            a.cmpi_b_a5(6, 0x5B)
            a.beq(f"{uid}_b3")
        a.bra(exit_lbl)

        a.label(f"{uid}_b1")
        a.movem_save(0xFFE0)
        a.move_l_imm_d((vhi << 16) | 0x0100, 0)
        a.move_l_imm_d(_f1616(sk.get("bolt1_vx", 5.5)), 4)
        a.move_l_imm_d(_f1616(sk.get("bolt1_vy", 4.25)), 5)
        a.bra(f"{uid}_sp")
        if bc >= 2:
            a.label(f"{uid}_b2")
            a.movem_save(0xFFE0)
            a.move_l_imm_d((vhi << 16) | 0x0200, 0)
            a.move_l_imm_d(_f1616(sk.get("bolt2_vx", 4.25)), 4)
            a.move_l_imm_d(_f1616(sk.get("bolt2_vy", 4.75)), 5)
            a.bra(f"{uid}_sp")
        if bc >= 3:
            a.label(f"{uid}_b3")
            a.movem_save(0xFFE0)
            a.move_l_imm_d((vhi << 16) | 0x0300, 0)
            a.move_l_imm_d(_f1616(sk.get("bolt3_vx", 3.0)), 4)
            a.move_l_imm_d(_f1616(sk.get("bolt3_vy", 5.25)), 5)

        a.label(f"{uid}_sp")
        a.emit_hex("34 2D 00 40 36 2D 00 44 04 43 00 18")
        a.cmpi_b_a5(0, 0x61)
        a.beq(f"{uid}_r")
        a.emit_hex("44 84 04 42 00 12")
        a.bra(f"{uid}_go")
        a.label(f"{uid}_r")
        a.emit_hex("06 42 00 12")
        a.label(f"{uid}_go")
        a.emit_hex("7C 00 1C 2D 00 61 E1 4E")
        a.emit(0x0046, fx_anim & 0xFF)
        a.move_l_lbl_to_d("sub_obj_diag_bolt", 1)
        a.emit_hex("7E 00")
        a.bsr("spawn_mod_obj")
        a.movem_rest(0x07FF)
        a.bra(exit_lbl)
        return

    # ------------------------------------------------------------------
    # 4. SKY_PILLAR: warning sigil + descending pillar strike (custom FX!)
    # ------------------------------------------------------------------
    if beh == "sky_pillar":
        a.cmpi_b_a5(0, 0x5B)
        a.bne(exit_lbl)
        if sk.get("antenna_flash", True):
            a.cmpi_b_a5(0, 0x59)
            a.beq(f"{uid}_ant")
        a.cmpi_b_a5(f_fire, 0x59)
        a.beq(f"{uid}_tgt")
        a.bra(exit_lbl)

        if sk.get("antenna_flash", True):
            a.label(f"{uid}_ant")
            a.movem_save(0xFFE0)
            a.emit_hex("34 2D 00 40 36 2D 00 9C 04 43 00 44 20 3C 00 70 03 00")
            a.move_l_lbl_to_d("sub_obj_once_fx", 1)
            a.emit_hex("78 00 7A 00")
            a.move_w_imm_d(FX_ANIM_IMPACT_BURST, 6)
            a.emit_hex("7E 00")
            a.bsr("spawn_mod_obj")
            a.movem_rest(0x07FF)
            a.bra(exit_lbl)

        a.label(f"{uid}_tgt")
        a.movem_save(0xFFE0)
        _emit_play_voice(a, vslot, voice_codes)
        fix_off = max(16, min(200, int(sk.get("fixed_offset_x", 96))))
        if sk.get("track_enemy", True):
            a.bsr("find_enemy")
            a.emit_hex("20 0A")
            a.beq(f"{uid}_noen")
            a.emit_hex("34 2A 00 40 36 2A 00 9C")
            a.bra(f"{uid}_pil")
        a.label(f"{uid}_noen")
        a.emit_hex("34 2D 00 40")
        a.cmpi_b_a5(0, 0x61)
        a.beq(f"{uid}_fxr")
        a.emit(0x0442, fix_off)
        a.bra(f"{uid}_fxy")
        a.label(f"{uid}_fxr")
        a.emit(0x0642, fix_off)
        a.label(f"{uid}_fxy")
        a.emit_hex("36 2D 00 9C")
        a.label(f"{uid}_pil")
        warn_f = max(2, min(40, int(sk.get("warning_frames", 10))))
        a.move_l_imm_d((vhi << 16) | 0x0100, 0)
        a.move_l_lbl_to_d("sub_obj_sky_pillar", 1)
        a.emit_hex("78 00 7A 00")
        a.move_w_imm_d(FX_ANIM_SIGIL, 6)
        a.move_w_imm_d(warn_f, 7)
        a.bsr("spawn_mod_obj")
        # Pass per-skill strike FX anim in $4A(a1); set bit8 (0x0100) if using tall sky_pillar beam!
        tag = (0x0100 if fx_key == "sky_pillar" else 0x0000) | (fx_anim & 0xFF)
        a.move_w_imm_a1(tag, 0x4A)
        a.movem_rest(0x07FF)
        a.bra(exit_lbl)
        return

    # ------------------------------------------------------------------
    # 5. BLINK_ASSAULT: vanish column + 2 1:1 clones + behind teleport
    # ------------------------------------------------------------------
    if beh == "blink_assault":
        a.cmpi_b_a5(0, 0x5B)
        a.bne(exit_lbl)
        a.cmpi_b_a5(0, 0x59)
        a.beq(f"{uid}_van")
        a.cmpi_b_a5(f_fire, 0x59)
        a.beq(f"{uid}_tp")
        a.bra(exit_lbl)

        a.label(f"{uid}_van")
        a.movem_save(0xFFE0)
        a.emit_hex("34 2D 00 40 36 2D 00 9C 20 3C 00 40 03 00")
        a.move_l_lbl_to_d("sub_obj_once_fx", 1)
        a.emit_hex("78 00 7A 00")
        a.move_w_imm_d(FX_ANIM_BLINK_BOLT, 6)
        a.emit_hex("7E 00")
        a.bsr("spawn_mod_obj")
        a.movem_rest(0x07FF)
        a.bra(exit_lbl)

        a.label(f"{uid}_tp")
        a.movem_save(0xFFE0)
        _emit_play_voice(a, vslot, voice_codes)
        if sk.get("spawn_clones", True):
            c1_dly = max(4, min(40, int(sk.get("clone1_delay", 14))))
            c2_dly = max(4, min(40, int(sk.get("clone2_delay", 17))))
            arr_spd = _f1616(sk.get("arrow_speed", 7.0))
            diag_vx = _f1616(float(sk.get("arrow_speed", 7.0)) * 0.75)

            a.emit_hex("34 2D 00 40 36 2D 00 9C")
            a.emit_hex("7C 00 1C 2D 00 61 E1 4E")
            a.emit(0x0046, FX_ANIM_CLONE_CAST)
            a.emit_hex("20 3C 00 40 01 00")
            a.move_l_lbl_to_d("sub_obj_mod_clone", 1)
            a.emit_hex("28 3C FF FC 80 00")
            a.cmpi_b_a5(0, 0x61)
            a.beq(f"{uid}_c1vx")
            a.emit_hex("44 84")
            a.label(f"{uid}_c1vx")
            a.emit_hex("7A 00")
            a.move_w_imm_d(c1_dly, 7)
            a.bsr("spawn_mod_obj")
            a.move_w_imm_a1(fx_anim & 0xFF, 0x4A)
            a.move_l_imm_d(arr_spd, 0)
            a.cmpi_b_a5(0, 0x61)
            a.beq(f"{uid}_c1d")
            a.emit_hex("44 80")
            a.label(f"{uid}_c1d")
            a.emit_hex("23 40 00 4C")
            a.clr_l_a1(0x54)

            a.emit_hex("20 3C 00 40 02 00 28 3C 00 02 80 00")
            a.cmpi_b_a5(0, 0x61)
            a.beq(f"{uid}_c2vx")
            a.emit_hex("44 84")
            a.label(f"{uid}_c2vx")
            a.emit_hex("2A 3C FF F8 C0 00")
            a.move_w_imm_d(c2_dly, 7)
            a.bsr("spawn_mod_obj")
            a.move_w_imm_a1(fx_anim & 0xFF, 0x4A)
            a.move_l_imm_d(diag_vx, 0)
            a.cmpi_b_a5(0, 0x61)
            a.beq(f"{uid}_c2d")
            a.emit_hex("44 80")
            a.label(f"{uid}_c2d")
            a.emit_hex("23 40 00 4C")
            a.move_l_imm_a1(0x0003C000, 0x54)

        tp_dist = max(16, min(140, int(sk.get("teleport_behind_dist", 52))))
        a.bsr("find_enemy")
        a.emit_hex("20 0A")
        a.beq(f"{uid}_tpd")
        a.emit_hex("30 2A 00 40 B0 6D 00 40")
        a.blt(f"{uid}_el")
        a.emit(0x0640, tp_dist)
        a.bsr("clamp_x_d0")
        a.emit_hex("3B 40 00 40")
        a.clr_w_a5(0x42)
        a.move_b_imm_a5(1, 0x61)
        a.emit_hex("00 6D 08 00 00 24")
        a.bra(f"{uid}_tpf")
        a.label(f"{uid}_el")
        a.emit(0x0440, tp_dist)
        a.bsr("clamp_x_d0")
        a.emit_hex("3B 40 00 40")
        a.clr_w_a5(0x42)
        a.move_b_imm_a5(0, 0x61)
        a.emit_hex("02 6D F7 FF 00 24")
        a.label(f"{uid}_tpf")
        a.emit_hex("34 2D 00 40 36 2D 00 9C 04 43 00 24 20 3C 00 70 03 00")
        a.move_l_lbl_to_d("sub_obj_once_fx", 1)
        a.emit_hex("78 00 7A 00")
        a.move_w_imm_d(FX_ANIM_IMPACT_BURST, 6)
        a.emit_hex("7E 00")
        a.bsr("spawn_mod_obj")
        a.label(f"{uid}_tpd")
        a.movem_rest(0x07FF)
        a.bra(exit_lbl)
        return

    # ------------------------------------------------------------------
    # 6. FUSION_HEAL: 2 merging clones + burst pillar + HP heal
    # ------------------------------------------------------------------
    if beh == "fusion_heal":
        merge_d = max(24, min(120, int(sk.get("clone_merge_dist", 72))))
        heal_hp = max(1, min(120, int(sk.get("heal_hp", 26))))
        extra_sp = max(0, min(150, int(sk.get("spirit_cost", 24))))
        merge_vx = _f1616(merge_d / 11.0)
        merge_vx_neg = _f1616(-(merge_d / 11.0))

        a.cmpi_b_a5(0, 0x5B)
        a.bne(exit_lbl)
        a.cmpi_b_a5(f_fire, 0x59)
        a.beq(f"{uid}_cln")
        a.cmpi_b_a5(f_late, 0x59)
        a.beq(f"{uid}_bst")
        a.bra(exit_lbl)

        a.label(f"{uid}_cln")
        a.movem_save(0xFFE0)
        _emit_play_voice(a, vslot, voice_codes)
        a.move_l_lbl_to_d("sub_obj_mod_clone", 1)
        a.emit_hex("36 2D 00 9C 34 2D 00 40")
        a.emit(0x0442, merge_d)
        a.move_l_imm_d(merge_vx, 4)
        a.emit_hex("7A 00 3C 3C 00 4D 20 3C 00 40 01 00 3E 3C 00 0B")
        a.bsr("spawn_mod_obj")
        a.move_w_imm_a1(1, 0x4A)  # 1 = vanish on end
        a.emit_hex("34 2D 00 40")
        a.emit(0x0642, merge_d)
        a.move_l_imm_d(merge_vx_neg, 4)
        a.emit_hex("3C 3C 01 4D 20 3C 00 40 02 00 3E 3C 00 0B")
        a.bsr("spawn_mod_obj")
        a.move_w_imm_a1(1, 0x4A)
        a.movem_rest(0x07FF)
        a.bra(exit_lbl)

        a.label(f"{uid}_bst")
        a.movem_save(0xFFE0)
        a.emit_hex("34 2D 00 40 36 2D 00 9C")
        a.move_l_imm_d((vhi << 16) | 0x0300, 0)
        a.move_l_lbl_to_d("sub_obj_once_fx", 1)
        a.emit_hex("78 00 7A 00")
        a.move_w_imm_d(fx_anim & 0xFF, 6)
        a.emit_hex("7E 00")
        a.bsr("spawn_mod_obj")
        a.emit_hex("30 2D 00 78")
        a.emit(0x0640, heal_hp)
        a.emit_hex("0C 40 00 DF")
        a.ble(f"{uid}_hp_ok")
        a.emit_hex("30 3C 00 DF")
        a.label(f"{uid}_hp_ok")
        a.emit_hex("3B 40 00 78 3B 40 00 7A 30 2D 00 B8")
        a.emit(0x0440, extra_sp)
        a.bge(f"{uid}_sp_ok")
        a.emit_hex("70 00")
        a.label(f"{uid}_sp_ok")
        a.emit_hex("3B 40 00 B8")
        a.movem_rest(0x07FF)
        a.bra(exit_lbl)
        return

    # ------------------------------------------------------------------
    # 7. NOVA_BURST (NEW!): 360° surrounding AoE explosion + dual shockwaves!
    # ------------------------------------------------------------------
    if beh == "nova_burst":
        a.cmpi_b_a5(0, 0x5B)
        a.bne(exit_lbl)
        a.cmpi_b_a5(0, 0x59)
        a.beq(f"{uid}_chg")
        a.cmpi_b_a5(f_fire, 0x59)
        a.beq(f"{uid}_boom")
        a.bra(exit_lbl)

        a.label(f"{uid}_chg")
        a.movem_save(0xFFE0)
        _emit_play_voice(a, vslot, voice_codes)
        a.emit_hex("34 2D 00 40")
        a.emit_hex("36 2D 00 44" if is_air else "36 2D 00 9C")
        a.emit_hex("04 43 00 20 20 3C 00 70 03 00")
        a.move_l_lbl_to_d("sub_obj_once_fx", 1)
        a.emit_hex("78 00 7A 00")
        a.move_w_imm_d(FX_ANIM_IMPACT_BURST, 6)
        a.emit_hex("7E 00")
        a.bsr("spawn_mod_obj")
        a.movem_rest(0x07FF)
        a.bra(exit_lbl)

        a.label(f"{uid}_boom")
        rad = max(16, min(96, int(sk.get("burst_radius", 38))))
        wspd = max(0.5, min(8.0, float(sk.get("wave_speed", 2.75))))
        a.movem_save(0xFFE0)
        # Center blast on self
        a.move_l_imm_d((vhi << 16) | 0x0100, 0)
        a.move_l_lbl_to_d("sub_obj_once_fx", 1)
        a.emit_hex("34 2D 00 40")
        a.emit_hex("36 2D 00 44" if is_air else "36 2D 00 9C")
        a.emit_hex("04 43 00 14 78 00 7A 00")
        a.move_w_imm_d(fx_anim & 0xFF, 6)
        a.emit_hex("7E 00")
        a.bsr("spawn_mod_obj")
        # Rightward expanding shockwave (+rad)
        a.move_l_imm_d((vhi << 16) | 0x0200, 0)
        a.emit_hex("34 2D 00 40")
        a.emit(0x0642, rad)
        a.move_l_imm_d(_f1616(wspd), 4)
        a.emit_hex("7A 00")
        a.move_w_imm_d(fx_anim & 0xFF, 6)
        a.emit_hex("7E 00")
        a.bsr("spawn_mod_obj")
        # Leftward expanding shockwave (-rad, hflip)
        a.move_l_imm_d((vhi << 16) | 0x0300, 0)
        a.emit_hex("34 2D 00 40")
        a.emit(0x0442, rad)
        a.move_l_imm_d(_f1616(-wspd), 4)
        a.emit_hex("7A 00")
        a.move_w_imm_d(0x0100 | (fx_anim & 0xFF), 6)
        a.emit_hex("7E 00")
        a.bsr("spawn_mod_obj")
        a.movem_rest(0x07FF)
        a.bra(exit_lbl)
        return

    # ------------------------------------------------------------------
    # 8. RISING_UPPER (NEW!): Shoryuken-style rising DP anti-air slash!
    # ------------------------------------------------------------------
    if beh == "rising_upper":
        rise_px = max(1, min(8, int(round(float(sk.get("rise_vy", 4.0))))))
        fwd_fx = _f1616(sk.get("forward_vx", 2.5))

        a.movem_save(0xFFE0)
        # Frame 0 tick 0: shout voice cleanly (defer rising slash FX to f_fire so close-range hit SFX never clobbers $A030 voice!)
        a.cmpi_b_a5(0, 0x59)
        a.bne(f"{uid}_chk1")
        a.cmpi_b_a5(0, 0x5B)
        a.bne(f"{uid}_move")
        _emit_play_voice(a, vslot, voice_codes)
        if anim_len <= 1:
            a.bra(f"{uid}_spfx")
        else:
            a.bra(f"{uid}_move")

        a.label(f"{uid}_chk1")
        a.cmpi_b_a5(f_fire, 0x59)
        a.bne(f"{uid}_move")
        a.cmpi_b_a5(0, 0x5B)
        a.bne(f"{uid}_move")

        a.label(f"{uid}_spfx")
        a.move_l_imm_d((vhi << 16) | 0x0100, 0)
        a.move_l_lbl_to_d("sub_obj_once_fx", 1)
        a.emit_hex("34 2D 00 40 36 2D 00 44 04 43 00 1C")
        a.move_l_imm_d(_f1616(1.5), 4)
        a.move_l_imm_d(_f1616(-float(rise_px)), 5)
        a.cmpi_b_a5(0, 0x61)
        a.beq(f"{uid}_fxr")
        a.emit_hex("44 84 04 42 00 12")
        a.bra(f"{uid}_fxgo")
        a.label(f"{uid}_fxr")
        a.emit_hex("06 42 00 12")
        a.label(f"{uid}_fxgo")
        a.emit_hex("7C 00 1C 2D 00 61 E1 4E")
        a.emit(0x0046, fx_anim & 0xFF)
        a.emit_hex("7E 00")
        a.bsr("spawn_mod_obj")

        a.label(f"{uid}_move")
        # Active rise during frames 0..2; smooth descent afterwards
        a.cmpi_b_a5(3, 0x59)
        a.bge(f"{uid}_desc")
        # Rise upward clamped to ground_y - 52
        a.emit_hex("30 2D 00 44")
        a.emit(0x0440, rise_px)
        a.emit_hex("32 2D 00 9C 04 41 00 34 B0 41")
        a.bge(f"{uid}_yok")
        a.emit_hex("30 01")
        a.label(f"{uid}_yok")
        a.emit_hex("3B 40 00 44")
        # Advance forward
        if fwd_fx != 0:
            a.move_l_imm_d(fwd_fx, 0)
            a.cmpi_b_a5(0, 0x61)
            a.beq(f"{uid}_ax")
            a.emit_hex("44 80")
            a.label(f"{uid}_ax")
            a.emit_hex("D1 AD 00 40 30 2D 00 40")
            a.bsr("clamp_x_d0")
            a.emit_hex("3B 40 00 40")
        if sk.get("sparks", True):
            a.emit_hex("10 2D 00 5B 02 40 00 03")
            a.bne(f"{uid}_end")
            a.jsr_abs(FN_DASH_SPARK)
        a.bra(f"{uid}_end")

        a.label(f"{uid}_desc")
        a.emit_hex("30 2D 00 44 06 40 00 05 B0 6D 00 9C")
        a.ble(f"{uid}_lset")
        a.emit_hex("30 2D 00 9C")
        a.label(f"{uid}_lset")
        a.emit_hex("3B 40 00 44")
        a.clr_w_a5(0x46)

        a.label(f"{uid}_end")
        a.movem_rest(0x07FF)
        a.bra(exit_lbl)
        return

    # ------------------------------------------------------------------
    # 9. SUPER_BARRAGE: levitate + 3 fan clones + 3 converging volley beams!
    # ------------------------------------------------------------------
    lev_h = max(0, min(48, int(sk.get("levitate_height", 24))))
    vol_vx = _f1616(sk.get("volley_speed", 7.25))
    f_w2 = min(4, max_f)
    f_land = min(6, max_f)

    a.cmpi_b_a5(0, 0x59)
    a.bne(f"{uid}_land")
    if lev_h > 0:
        a.emit_hex("30 2D 00 9C")
        a.emit(0x0440, lev_h)
        a.emit_hex("B0 6D 00 44")
        a.bge(f"{uid}_f0v")
        a.emit_hex("04 6D 00 03 00 44")
    a.label(f"{uid}_f0v")
    a.cmpi_b_a5(0, 0x5B)
    a.bne(exit_lbl)
    _emit_play_voice(a, vslot, voice_codes)
    a.movem_save(0xFFE0)
    a.emit_hex("34 2D 00 40 36 2D 00 9C 04 43 00 28 20 3C 00 70 03 00")
    a.move_l_lbl_to_d("sub_obj_once_fx", 1)
    a.emit_hex("78 00 7A 00")
    a.move_w_imm_d(FX_ANIM_IMPACT_BURST, 6)
    a.emit_hex("7E 00")
    a.bsr("spawn_mod_obj")
    a.movem_rest(0x07FF)
    a.bra(exit_lbl)

    a.label(f"{uid}_land")
    a.cmpi_b_a5(f_land, 0x59)
    a.bne(f"{uid}_trig")
    a.emit_hex("30 2D 00 44 06 40 00 04 B0 6D 00 9C")
    a.ble(f"{uid}_lset")
    a.emit_hex("30 2D 00 9C")
    a.label(f"{uid}_lset")
    a.emit_hex("3B 40 00 44")
    a.clr_w_a5(0x46)
    a.bra(exit_lbl)

    a.label(f"{uid}_trig")
    a.cmpi_b_a5(0, 0x5B)
    a.bne(exit_lbl)
    if sk.get("wave1_clones", True):
        a.cmpi_b_a5(f_fire, 0x59)
        a.beq(f"{uid}_w1")
    if sk.get("wave2_volley", True):
        a.cmpi_b_a5(f_w2, 0x59)
        a.beq(f"{uid}_w2")
    a.bra(exit_lbl)

    if sk.get("wave1_clones", True):
        a.label(f"{uid}_w1")
        a.movem_save(0xFFE0)
        a.move_l_lbl_to_d("sub_obj_mod_clone", 1)
        a.emit_hex("7C 00 1C 2D 00 61 E1 4E")
        a.emit(0x0046, FX_ANIM_CLONE_CAST)

        # Clone 1
        a.emit_hex("34 2D 00 40 36 2D 00 9C 04 43 00 12 28 3C FF FA 00 00")
        a.cmpi_b_a5(0, 0x61); a.beq(f"{uid}_c1x"); a.emit_hex("44 84")
        a.label(f"{uid}_c1x")
        a.emit_hex("2A 3C FF F9 00 00 20 3C 00 40 01 00 3E 3C 00 0F")
        a.bsr("spawn_mod_obj")
        a.move_w_imm_a1(fx_anim & 0xFF, 0x4A)
        a.move_l_imm_d(_f1616(float(sk.get("volley_speed", 7.25)) * 0.9), 0)
        a.cmpi_b_a5(0, 0x61); a.beq(f"{uid}_c1v"); a.emit_hex("44 80")
        a.label(f"{uid}_c1v")
        a.emit_hex("23 40 00 4C")
        a.move_l_imm_a1(0x00028000, 0x54)

        # Clone 2
        a.emit_hex("34 2D 00 40 36 2D 00 9C 04 43 00 10 28 3C 00 08 80 00")
        a.cmpi_b_a5(0, 0x61); a.beq(f"{uid}_c2x"); a.emit_hex("44 84")
        a.label(f"{uid}_c2x")
        a.emit_hex("2A 3C FF FD 80 00 20 3C 00 40 02 00 3E 3C 00 0D")
        a.bsr("spawn_mod_obj")
        a.move_w_imm_a1(fx_anim & 0xFF, 0x4A)
        a.move_l_imm_d(vol_vx, 0)
        a.cmpi_b_a5(0, 0x61); a.beq(f"{uid}_c2v"); a.emit_hex("44 80")
        a.label(f"{uid}_c2v")
        a.emit_hex("23 40 00 4C")
        a.clr_l_a1(0x54)

        # Clone 3
        a.emit_hex("34 2D 00 40 36 2D 00 9C 04 43 00 08 28 3C FF F8 00 00")
        a.cmpi_b_a5(0, 0x61); a.beq(f"{uid}_c3x"); a.emit_hex("44 84")
        a.label(f"{uid}_c3x")
        a.emit_hex("2A 3C 00 02 00 00 20 3C 00 40 03 00 3E 3C 00 11")
        a.bsr("spawn_mod_obj")
        a.move_w_imm_a1(fx_anim & 0xFF, 0x4A)
        a.move_l_imm_d(vol_vx, 0)
        a.cmpi_b_a5(0, 0x61); a.beq(f"{uid}_c3v"); a.emit_hex("44 80")
        a.label(f"{uid}_c3v")
        a.emit_hex("23 40 00 4C")
        a.clr_l_a1(0x54)
        a.movem_rest(0x07FF)
        a.bra(exit_lbl)

    if sk.get("wave2_volley", True):
        a.label(f"{uid}_w2")
        a.movem_save(0xFFE0)
        a.move_l_lbl_to_d("sub_obj_diag_bolt", 1)
        a.emit_hex("34 2D 00 40")
        a.move_l_imm_d(vol_vx, 4)
        a.cmpi_b_a5(0, 0x61)
        a.beq(f"{uid}_w2r")
        a.emit_hex("44 84 04 42 00 12")
        a.bra(f"{uid}_w2go")
        a.label(f"{uid}_w2r")
        a.emit_hex("06 42 00 12")
        a.label(f"{uid}_w2go")
        a.emit_hex("7C 00 1C 2D 00 61 E1 4E")
        a.emit(0x0046, fx_anim & 0xFF)
        a.emit_hex("36 2D 00 9C 04 43 00 46 2A 3C 00 02 80 00")
        a.move_l_imm_d((vhi << 16) | 0x0100, 0)
        a.emit_hex("7E 00")
        a.bsr("spawn_mod_obj")
        a.emit_hex("36 2D 00 9C 04 43 00 2A 7A 00")
        a.move_l_imm_d((vhi << 16) | 0x0200, 0)
        a.emit_hex("7E 00")
        a.bsr("spawn_mod_obj")
        a.emit_hex("36 2D 00 9C 04 43 00 10 7A 00")
        a.move_l_imm_d((vhi << 16) | 0x0300, 0)
        a.emit_hex("7E 00")
        a.bsr("spawn_mod_obj")
        a.movem_rest(0x07FF)
    a.bra(exit_lbl)


# Hybrid Vanilla+Custom command scratch WRAM: 64 bytes (4 seats x 16 bytes @ 0xFFFD80..0xFFFDBF)
# Seat layout: +0..5 = hybrid $A8..$AD timers, +6..11 = hybrid $B0..$B5 steps, +12 = hybrid $6B latch, +13 = native $6B backup
HYBRID_WRAM_BASE = 0x00FFFD80

def assemble_parametric_m68k_engine(
    skills: dict[str, Any] | None = None,
    *,
    anim_frame_counts: dict[int, int] | None = None,
    char_id: int = 0x0014,
    arena: dict[str, int] | None = None,
    voice_codes: list[int] | None = None,
    hybrid_mode: bool = False,
) -> tuple[bytes, dict[str, int]]:
    """Compile the character's modular 7-skill JSON into verified 68000 machine code @ arena['engine'] (<= 12KB)."""
    cfg = normalize_skills_commands(skills)
    afc = anim_frame_counts or {}
    ar = arena if arena is not None else get_mod_arena(0)
    eng_base = int(ar["engine"])
    fx_bank_addr = int(ar["fx_bank"])
    fx_meta_addr = int(ar["fx_meta"])
    fx_anim_addr = int(ar["fx_anim"])
    fx_hbox_addr = int(ar["fx_hbox"])
    cid = int(char_id) & 0xFFFF
    a = M68KAsm(eng_base)

    # 1. FX Bank Hook (called from 0x013170, 0x012CCE, 0x0134FC for any vanilla/CPU projectile spawns)
    a.label("hook_fx_bank")
    a.move_l_imm_a5(0x00240000, 0x20)
    a.emit_hex("20 0D 02 80 FF FF FC 00 20 40")
    a.emit(0x0C68, cid, 0x0020)  # cmpi.w #cid, $20(a0)
    a.bne("hfx_ret")
    a.label("hook_fx_bank_apply")
    if not hybrid_mode:
        # In Hybrid vanilla-mod mode, leave native projectiles on ROM 0x00240000 untouched;
        # custom modular skills already bind arena FX tables directly inside `spawn_mod_obj`!
        a.move_l_imm_a5(fx_bank_addr, 0x20)
        a.move_l_imm_a5(fx_meta_addr, 0x1C)
        a.move_l_imm_a5(fx_anim_addr, 0x50)
        a.move_l_imm_a5(fx_hbox_addr, 0x8C)
    a.label("hfx_ret")
    a.rts()

    # 2. Helper: find_enemy -> A2
    a.label("find_enemy")
    a.emit_hex("24 7C 00 FF 84 00 70 03")
    a.label("fe_loop")
    a.emit_hex("B5 CD")
    a.beq("fe_next")
    a.emit_hex("4A 6A 00 04")
    a.beq("fe_next")
    a.emit_hex("4A 6A 00 78")
    a.ble("fe_next")
    a.emit_hex("12 2D 00 6E B2 2A 00 6E")
    a.bne("fe_found")
    a.label("fe_next")
    a.emit_hex("D5 FC 00 00 04 00")
    a._branch(0x51C8, "fe_loop")
    a.emit_hex("95 CA")
    a.label("fe_found")
    a.rts()

    # 3. Helper: clamp_x_d0
    a.label("clamp_x_d0")
    a.emit_hex("32 38 A0 12 04 41 01 24 B0 41")
    a.bge("cx_chk_hi")
    a.emit_hex("30 01")
    a.label("cx_chk_hi")
    a.emit_hex("06 41 01 08 B0 41")
    a.ble("cx_done")
    a.emit_hex("30 01")
    a.label("cx_done")
    a.rts()

    # 4. Helper: spawn_mod_obj (returns A1 = spawned sub-object)
    a.label("spawn_mod_obj")
    a.movem_save(0xC000)
    a.emit_hex("22 4D D2 C0")
    a.clr_w_a1(0x06)
    for disp in (0x28, 0x2C, 0x30, 0x34, 0x38, 0x4C, 0x54):
        a.clr_l_a1(disp)
    for disp in (0x3C, 0x4A):
        a.clr_w_a1(disp)
    for disp in (0x59, 0x60, 0x64, 0x69, 0x6A, 0x6D, 0x77):
        a.clr_b_a1(disp)
    a.emit_hex("23 41 00 00")
    a.move_w_imm_a1(0x0100, 0x04)
    a.move_w_imm_a1(0x0002, 0x06)
    a.move_b_imm_a1(0xFF, 0x76)
    a.emit_hex("13 6D 00 6E 00 6E 13 6D 00 70 00 70 52 29 00 70")
    a.move_l_imm_a1(fx_meta_addr, 0x1C)
    a.move_l_imm_a1(fx_bank_addr, 0x20)
    a.move_l_imm_a1(fx_anim_addr, 0x50)
    a.move_l_imm_a1(fx_hbox_addr, 0x8C)
    a.emit_hex("32 2D 00 24 02 41 67 FF 48 40 D2 40 48 40 82 78 A0 3E 33 41 00 24")
    a.emit_hex("33 6D 00 9C 00 9C 33 42 00 40")
    a.clr_w_a1(0x42)
    a.emit_hex("33 43 00 44")
    a.clr_w_a1(0x46)
    a.emit_hex("23 44 00 10 23 45 00 14")
    a.emit_hex("13 46 00 5F 32 06 E0 49 13 41 00 61 4A 01")
    a.beq("sp_no_hflip")
    a.emit_hex("00 69 08 00 00 24")
    a.label("sp_no_hflip")
    a.emit_hex("33 6D 00 3E 00 3E 13 6D 00 26 00 26 59 29 00 26")
    a.move_l_imm_a1(0xFFFFFFFF, 0x94)
    a.move_b_imm_a1(0x08, 0x5A)
    a.move_b_imm_a1(0xFF, 0x5B)
    a.move_w_imm_a1(0x00FF, 0x78)
    a.emit_hex("33 47 00 48")
    a.movem_rest(0x0003)
    a.rts()

    # 5. Sub-Object: sub_obj_once_fx
    a.label("sub_obj_once_fx")
    a.emit_hex("4A 38 F5 50")
    a.bmi("once_draw")
    a.emit_hex("4A 38 F5 5A")
    a.bne("once_draw")
    a.emit_hex("20 2D 00 10 D1 AD 00 40 20 2D 00 14 D1 AD 00 44")
    a.clr_b_a5(0x6A)
    a.jsr_abs(FN_FX_ANIM_TICK)
    a.cmpi_b_a5(1, 0x60)
    a.bne("once_draw")
    a.jmp_abs(FN_OBJ_DESTROY)
    a.label("once_draw")
    a.jsr_abs(FN_DRAW_SPRITE)
    a.jsr_abs(FN_CHECK_COLLIDE)
    a.jmp_abs(FN_OBJ_RENDER_RET)

    # 6. Sub-Object: sub_obj_diag_bolt (supports horizontal, upward, AND downward projectiles!)
    a.label("sub_obj_diag_bolt")
    a.emit_hex("4A 38 F5 50")
    a.bmi("diag_draw")
    a.emit_hex("4A 38 F5 5A")
    a.bne("diag_draw")
    a.clr_b_a5(0x6A)
    a.jsr_abs(FN_FX_ANIM_TICK)
    a.emit_hex("08 2D 00 00 00 89")
    a.bne("diag_kill")
    a.emit_hex("20 2D 00 10 D1 AD 00 40 20 2D 00 14 D1 AD 00 44")
    a.emit_hex("30 2D 00 9C B0 6D 00 44")
    a.ble("diag_ground_splash")
    a.emit_hex("30 2D 00 40 32 38 A0 12 04 41 01 60 B0 41")
    a.blt("diag_kill")
    a.emit_hex("06 41 01 80 B0 41")
    a.bgt("diag_kill")
    a.label("diag_draw")
    a.jsr_abs(FN_DRAW_SPRITE)
    a.jsr_abs(FN_CHECK_COLLIDE)
    a.jmp_abs(FN_OBJ_RENDER_RET)
    a.label("diag_ground_splash")
    a.emit_hex("4A AD 00 14")
    a.ble("diag_kill")
    a.emit_hex("30 2D 00 9C 04 40 00 08 3B 40 00 44")
    a.clr_w_a5(0x46)
    a.label("sub_obj_impact")
    a.clr_l_a5(0x10)
    a.clr_l_a5(0x14)
    a.move_b_imm_a5(FX_ANIM_IMPACT_BURST, 0x5F)
    a.clr_b_a5(0x59)
    a.move_b_imm_a5(0xFF, 0x5B)
    a.clr_b_a5(0x60)
    a.move_l_lbl_to_d("sub_obj_once_fx", 0)
    a.emit_hex("2B 40 00 00")
    a.jmp_lbl("sub_obj_once_fx")
    a.label("diag_kill")
    a.jmp_abs(FN_OBJ_DESTROY)

    # 7. Sub-Object: sub_obj_sky_pillar (dynamically reads per-skill strike FX anim from $4A(a5)!)
    a.label("sub_obj_sky_pillar")
    a.emit_hex("4A 38 F5 50")
    a.bmi("pil_draw")
    a.emit_hex("4A 38 F5 5A")
    a.bne("pil_draw")
    a.emit_hex("30 2D 00 48")
    a.bmi("pil_phase1")
    a.beq("pil_trigger_strike")
    a.emit_hex("53 6D 00 48")
    a.clr_b_a5(0x6A)
    a.jsr_abs(FN_FX_ANIM_TICK)
    a.bra("pil_draw")
    a.label("pil_trigger_strike")
    a.move_w_imm_a5(0xFFFF, 0x48)
    a.emit_hex("10 2D 00 4B")  # move.b $4B(a5), d0 (low byte of $4A = per-skill FX anim ID)
    a.bne("pil_has_anim")
    a.emit_hex("10 3C 00")
    a.emit_bytes(bytes([FX_ANIM_PILLAR]))
    a.label("pil_has_anim")
    a.emit_hex("1B 40 00 5F")  # move.b d0, $5F(a5)
    a.clr_b_a5(0x59)
    a.move_b_imm_a5(0xFF, 0x5B)
    a.clr_b_a5(0x60)
    a.movem_save(0xFFE0)
    a.emit_hex("2F 0D 20 0D 02 80 FF FF FC 00 34 2D 00 40 36 2D 00 44")
    # Save tall-beam bit8 ($4A(a5) high byte) in d7 before changing a5!
    a.emit_hex("1E 2D 00 4A 2A 40")
    a.emit_hex("4A 07")  # tst.b d7 -> only spawn tall upper beam extension when fx_sprite == sky_pillar
    a.beq("pil_skip_ext")
    a.emit_hex("04 43 00 3E 20 3C 00 50 02 00")
    a.move_l_lbl_to_d("sub_obj_once_fx", 1)
    a.emit_hex("78 00 7A 00 3C 3C 00 51 7E 00")
    a.bsr("spawn_mod_obj")
    a.emit_hex("06 43 00 36")
    a.bra("pil_do_splash")
    a.label("pil_skip_ext")
    a.emit_hex("04 43 00 08")
    a.label("pil_do_splash")
    a.emit_hex("20 3C 00 70 03 00")
    a.move_l_lbl_to_d("sub_obj_once_fx", 1)
    a.emit_hex("78 00 7A 00")
    a.move_w_imm_d(FX_ANIM_IMPACT_BURST, 6)
    a.emit_hex("7E 00")
    a.bsr("spawn_mod_obj")
    a.emit_hex("2A 5F")
    a.movem_rest(0x07FF)
    a.clr_b_a5(0x6A)
    a.jsr_abs(FN_FX_ANIM_TICK)
    a.bra("pil_draw")
    a.label("pil_phase1")
    a.clr_b_a5(0x6A)
    a.jsr_abs(FN_FX_ANIM_TICK)
    a.cmpi_b_a5(1, 0x60)
    a.bne("pil_draw")
    a.jmp_abs(FN_OBJ_DESTROY)
    a.label("pil_draw")
    a.jsr_abs(FN_DRAW_SPRITE)
    a.jsr_abs(FN_CHECK_COLLIDE)
    a.jmp_abs(FN_OBJ_RENDER_RET)

    # 8. Sub-Object: sub_obj_mod_clone (dynamically transforms into $4B(a5) per-skill FX anim!)
    a.label("sub_obj_mod_clone")
    a.emit_hex("4A 38 F5 50")
    a.bmi("cln_draw")
    a.emit_hex("4A 38 F5 5A")
    a.bne("cln_draw")
    a.emit_hex("30 2D 00 48")
    a.ble("cln_transform")
    a.emit_hex("53 6D 00 48")
    a.emit_hex("20 2D 00 10 D1 AD 00 40 20 2D 00 14 D1 AD 00 44")
    a.emit_hex("30 2D 00 40")
    a.bsr("clamp_x_d0")
    a.emit_hex("3B 40 00 40 30 2D 00 9C B0 6D 00 44")
    a.bge("cln_y_ok")
    a.emit_hex("3B 6D 00 9C 00 44")
    a.clr_w_a5(0x46)
    a.label("cln_y_ok")
    a.cmpi_w_a5(1, 0x4A)
    a.beq("cln_tick")
    a.emit_hex("20 2D 00 10 E6 80 91 AD 00 10 20 2D 00 14 E6 80 91 AD 00 14")
    a.label("cln_tick")
    a.clr_b_a5(0x6A)
    a.jsr_abs(FN_FX_ANIM_TICK)
    a.cmpi_b_a5(1, 0x60)
    a.bne("cln_draw")
    a.clr_b_a5(0x59)
    a.move_b_imm_a5(0xFF, 0x5B)
    a.clr_b_a5(0x60)
    a.label("cln_draw")
    a.emit_hex("20 0D E0 88 D0 6D 00 48 02 40 00 03")
    a.beq("cln_skip_draw")
    a.jsr_abs(FN_DRAW_SPRITE)
    a.jsr_abs(FN_CHECK_COLLIDE)
    a.jmp_abs(FN_OBJ_RENDER_RET)
    a.label("cln_skip_draw")
    a.jsr_abs(FN_CHECK_COLLIDE)
    a.jmp_abs(FN_OBJ_RENDER_RET)
    a.label("cln_transform")
    a.cmpi_w_a5(1, 0x4A)
    a.beq("cln_vanish")
    a.emit_hex("06 6D 00 30 00 24 04 6D 00 22 00 44")
    a.emit_hex("2B 6D 00 4C 00 10 2B 6D 00 54 00 14")
    a.emit_hex("10 2D 00 4B")  # per-skill FX anim ID in low byte of $4A
    a.bne("cln_set_fx")
    a.emit_hex("10 3C 00")
    a.emit_bytes(bytes([FX_ANIM_DIAG]))
    a.label("cln_set_fx")
    a.emit_hex("1B 40 00 5F")
    a.clr_b_a5(0x59)
    a.move_b_imm_a5(0xFF, 0x5B)
    a.clr_b_a5(0x60)
    a.move_l_lbl_to_d("sub_obj_diag_bolt", 0)
    a.emit_hex("2B 40 00 00")
    a.jmp_lbl("sub_obj_diag_bolt")
    a.label("cln_vanish")
    a.jmp_abs(FN_OBJ_DESTROY)

    # 8b. Skill-Forge v1.8 Programmable 68000 Helpers (emitted only when at least one skill uses custom_script!)
    if any(cfg[k].get("enabled", True) and cfg[k].get("behavior") == "custom_script" for k in SKILL_ORDER):
        from .skill_forge import emit_body_bomb_hooks, emit_skill_forge_helpers
        emit_skill_forge_helpers(a, skills=cfg)
        emit_body_bomb_hooks(a, cfg, cid, ar)

    # 9. Unified Ground Special Dispatcher: mod_st21 (hook @ 0x01AEFA — runs ALL 6 ground skills via $4C = slot_idx!)
    a.label("mod_st21")
    a.cmpi_w_a5(cid, 0x20)
    a.bne("st21_orig")
    a.label("mod_st21_body")
    if hybrid_mode:
        # In Hybrid mode, custom modular skills tag $4C(a5) with bit 7 (0x80 | slot_idx);
        # native Yusuke Shotgun (State 0x21 with $4C bit 7 clear) falls straight through!
        a.btst_b_a5(7, 0x4C)
        a.beq("st21_orig")
    a.cmpi_b_a5(1, 0x60)
    a.bne("st21_dispatch")
    if hybrid_mode:
        a.clr_b_a5(0x4C)
    # Safe ground-Y restoration on finish (for rising_upper & super_barrage!)
    a.emit_hex("3B 6D 00 9C 00 44")
    a.clr_w_a5(0x46)
    a.jsr_abs(FN_TO_NEUTRAL)
    a.jmp_abs(FN_FIGHTER_EXIT)

    a.label("st21_dispatch")
    ground_slots = [0, 1, 3, 4, 5, 6]
    slot_tag_mask = 0x80 if hybrid_mode else 0x00
    for si in ground_slots:
        k = SKILL_ORDER[si]
        if cfg[k].get("enabled", True):
            a.cmpi_b_a5(slot_tag_mask | si, 0x4C)
            a.beq(f"slot_run_{si}")
    a.label("st21_exit")
    a.jmp_abs(FN_FIGHTER_EXIT)

    for si in ground_slots:
        k = SKILL_ORDER[si]
        if not cfg[k].get("enabled", True):
            continue
        a.label(f"slot_run_{si}")
        aid = int(cfg[k]["anim_id"])
        alen = int(afc.get(aid, 8))
        _emit_skill_behavior_handler(
            a, si, cfg[k], is_air=False, exit_lbl="st21_exit", anim_len=alen, voice_codes=voice_codes
        )

    a.label("st21_orig")
    a.cmpi_b_a5(1, 0x60)
    a.jmp_abs(0x01AF00)

    # 10. Unified Air Special Dispatcher: mod_st22 (hook @ 0x01AFC8 — runs slot 2 `air_barrage`!)
    a.label("mod_st22")
    a.cmpi_w_a5(cid, 0x20)
    a.bne("st22_orig")
    a.label("mod_st22_body")
    if hybrid_mode:
        # Native Yusuke Air Rei-Gun (State 0x22 with $4C bit 7 clear) falls straight through!
        a.btst_b_a5(7, 0x4C)
        a.beq("st22_orig")
    air_sk = cfg["air_barrage"]
    if air_sk.get("enabled", True):
        a.cmpi_b_a5(1, 0x60)
        a.bne("st22_run")
        if hybrid_mode:
            a.clr_b_a5(0x4C)
        a.jmp_abs(0x01B13E)
        a.label("st22_run")
        alen = int(afc.get(int(air_sk["anim_id"]), 8))
        _emit_skill_behavior_handler(
            a, 2, air_sk, is_air=True, exit_lbl="st22_exit", anim_len=alen, voice_codes=voice_codes
        )
        a.label("st22_exit")
        a.jmp_abs(FN_FIGHTER_EXIT)
    a.label("st22_orig")
    a.cmpi_b_a5(1, 0x60)
    a.jmp_abs(0x01AFCE)

    # 11. Graceful CPU-AI compatibility passthroughs for vanilla hooks (0x01A2F2, 0x01A430, 0x018F00, 0x01B146)
    a.label("mod_st15")
    a.emit_hex("2B 6D 00 9C 00 44")
    a.jmp_abs(0x01A2F8)

    a.label("mod_st17")
    a.cmpi_b_a5(1, 0x60)
    a.jmp_abs(0x01A436)

    a.label("mod_enter_st21")
    a.move_b_imm_a5(0x21, 0x5D)
    a.cmpi_w_a5(cid, 0x20)
    a.bne("ent21_orig")
    a.label("mod_enter_st21_body")
    if hybrid_mode:
        # Preserve native State 0x21 (Yusuke Shotgun) cleanly whenever called via 0x018EF0!
        a.clr_b_a5(0x4C)
        a.move_b_imm_a5(0xA6, 0x5F)
        a.jmp_abs(ADDR_ENTER_ST21_TAIL)
    else:
        # If vanilla CPU AI calls 0x018EF0 directly, map to Slot 3 (Sky) or Slot 5 (Heal)
        a.btst_b_a5(6, 0x73)
        a.bne("ent21_heal")
        a.move_b_imm_a5(3, 0x4C)
        a.move_b_imm_a5(int(cfg["sky_strike"]["anim_id"]) & 0xFF, 0x5F)
        a.jmp_abs(ADDR_ENTER_ST21_TAIL)
        a.label("ent21_heal")
        a.move_b_imm_a5(5, 0x4C)
        a.move_b_imm_a5(int(cfg["fusion_heal"]["anim_id"]) & 0xFF, 0x5F)
        a.jmp_abs(ADDR_ENTER_ST21_TAIL)
    a.label("ent21_orig")
    a.move_b_imm_a5(0xA6, 0x5F)
    a.jmp_abs(ADDR_ENTER_ST21_TAIL)

    a.label("mod_st23")
    a.cmpi_b_a5(1, 0x60)
    a.jmp_abs(0x01B14C)

    code, labels = a.link()
    assert len(code) <= 0x3000, f"Modular 68000 Engine exceeded 12KB limit: {len(code)}B"
    return code, labels


def assemble_multi_mod_dispatcher(
    entries: list[dict[str, Any]],
    *,
    base: int = DISPATCH_BASE,
) -> tuple[bytes, dict[str, int]]:
    """Compile a shared 68000 state & FX dispatcher @ DISPATCH_BASE (0x002D8000) routing 1..4 concurrent Mods.

    Each item in `entries` must contain:
      - `char_id`: 16-bit fighter ID (`$20(a5)` high word, i.e. `0x000E + slot * 2`)
      - `labels`: label dict returned by `assemble_parametric_m68k_engine(...)`
    All unpatched vanilla fighters cleanly fall through to Treasure's original handlers!
    """
    a = M68KAsm(base)

    # 1. Shared FX Bank Hook (0x013170 / 0x012CCE / 0x0134FC)
    a.label("hook_fx_bank")
    a.move_l_imm_a5(0x00240000, 0x20)
    a.emit_hex("20 0D 02 80 FF FF FC 00 20 40")  # a0 = owner fighter base
    for i, ent in enumerate(entries):
        cid = int(ent["char_id"]) & 0xFFFF
        nxt = f"dfx_n{i}"
        a.emit(0x0C68, cid, 0x0020)  # cmpi.w #cid, $20(a0)
        a.bne(nxt)
        a.jmp_abs(int(ent["labels"]["hook_fx_bank_apply"]))
        a.label(nxt)
    a.rts()

    # 2. Shared State 0x21 Dispatcher (0x01AEFA)
    a.label("mod_st21")
    for i, ent in enumerate(entries):
        cid = int(ent["char_id"]) & 0xFFFF
        nxt = f"d21_n{i}"
        a.cmpi_w_a5(cid, 0x20)
        a.bne(nxt)
        a.jmp_abs(int(ent["labels"]["mod_st21_body"]))
        a.label(nxt)
    a.cmpi_b_a5(1, 0x60)
    a.jmp_abs(0x01AF00)

    # 3. Shared State 0x22 Dispatcher (0x01AFC8)
    a.label("mod_st22")
    for i, ent in enumerate(entries):
        cid = int(ent["char_id"]) & 0xFFFF
        nxt = f"d22_n{i}"
        a.cmpi_w_a5(cid, 0x20)
        a.bne(nxt)
        a.jmp_abs(int(ent["labels"]["mod_st22_body"]))
        a.label(nxt)
    a.cmpi_b_a5(1, 0x60)
    a.jmp_abs(0x01AFCE)

    # 4. Shared Entry 0x018F00 Dispatcher
    a.label("mod_enter_st21")
    a.move_b_imm_a5(0x21, 0x5D)
    for i, ent in enumerate(entries):
        cid = int(ent["char_id"]) & 0xFFFF
        nxt = f"de21_n{i}"
        a.cmpi_w_a5(cid, 0x20)
        a.bne(nxt)
        a.jmp_abs(int(ent["labels"]["mod_enter_st21_body"]))
        a.label(nxt)
    a.move_b_imm_a5(0xA6, 0x5F)
    a.jmp_abs(ADDR_ENTER_ST21_TAIL)

    # 5. Shared passthroughs (0x01A2F2, 0x01A430, 0x01B146)
    a.label("mod_st15")
    a.emit_hex("2B 6D 00 9C 00 44")
    a.jmp_abs(0x01A2F8)

    a.label("mod_st17")
    a.cmpi_b_a5(1, 0x60)
    a.jmp_abs(0x01A436)

    a.label("mod_st23")
    a.cmpi_b_a5(1, 0x60)
    a.jmp_abs(0x01B14C)

    bomb_users = [ent for ent in entries if "body_bombs_hit" in ent["labels"]]
    if bomb_users:
        a.label("body_bombs_hit")
        for i, ent in enumerate(bomb_users):
            a.emit(0x0C6B, int(ent["char_id"]), 0x0020)
            a.bne(f"bomb_user_{i+1}")
            a.jmp_abs(ent["labels"]["body_bombs_hit"])
            a.label(f"bomb_user_{i+1}")
        a.emit_hex("91 6C 00 78 10 2B 00 66")
        a.rts()
        orbit_users = [ent for ent in bomb_users if "body_bombs_draw" in ent["labels"]]
        a.label("body_bombs_round_reset")
        a.jmp_abs((orbit_users or bomb_users)[0]["labels"]["body_bombs_round_reset"])
        if orbit_users:
            a.label("body_bombs_draw")
            for i, ent in enumerate(orbit_users):
                a.cmpi_w_a5(int(ent["char_id"]),0x20)
                a.bne(f"orbit_user_{i+1}")
                a.jmp_abs(ent["labels"]["body_bombs_draw"])
                a.label(f"orbit_user_{i+1}")
            a.jmp_abs(FN_DRAW_SPRITE)
        launch_users = [ent for ent in bomb_users if "body_bombs_launch" in ent["labels"]]
        if launch_users:
            a.label("body_bombs_launch")
            for i, ent in enumerate(launch_users):
                a.emit(0x0C6B, int(ent["char_id"]), 0x20)
                a.bne(f"bomb_launch_user_{i+1}")
                a.jmp_abs(ent["labels"]["body_bombs_launch"])
                a.label(f"bomb_launch_user_{i+1}")
            a.emit_hex("D4 FC 00 10 B4 F8 A0 08")
            a.rts()

    code, labels = a.link()
    assert len(code) <= 0x1000, f"Multi-Mod dispatcher exceeded 4KB limit: {len(code)}B"
    return code, labels


def _motion_spec_for_skill(sk: dict[str, Any]) -> tuple[str, str]:
    """Return canonical deduplication key `(detector_kind, spec_id)` for a normalized skill config."""
    mot = sk["cmd_motion"]
    btn = sk["cmd_button"]
    meta = CMD_MOTION_BY_ID[mot]
    kind = meta["kind"]
    if kind == "mash":
        if btn == "A":
            return ("btn_mash", "mash_a")
        if btn == "B":
            return ("btn_mash", "mash_b")
        return ("mash_any_ab", "mash_ab")
    if kind == "ab":
        return ("btn_mash", "ab")
    if kind == "charge":
        return ("charge", mot)
    return ("dir_seq", mot)


def _motion_priority_len(spec: tuple[str, str]) -> int:
    kind, sid = spec
    if kind == "charge":
        return 10
    if kind == "dir_seq":
        return len(CMD_MOTION_BY_ID[sid]["seq"])
    if kind == "btn_mash":
        return 2 if sid == "ab" else 3
    return 3


def assemble_custom_command_engine(
    skills: dict[str, Any] | None = None,
    *,
    cmd_base: int = CMD_ENGINE_BASE,
    hybrid_orig: dict[str, Any] | None = None,
) -> tuple[bytes, dict[str, int]]:
    """Compile per-skill custom command detector + unified State 0x21/0x22 entry stubs @ `cmd_base` (<= 4KB).

    When `hybrid_orig` is supplied (for Vanilla Fighter Hybrid Mods):
      - `mod_cmd_detect` runs the fighter's authentic native command detector first, then swaps
        `$A8..$AD` / `$B0..$B5` / `$6B` into an isolated per-seat WRAM scratch buffer (`HYBRID_WRAM_BASE`)
        so custom modular skills NEVER collide with any native command slot!
      - `mod_cmd_ground` & `mod_cmd_air` check enabled custom modular skills first (tagging `$4C = 0x80 | slot_idx`),
        and seamlessly fall through to the fighter's authentic native `cmd_gnd` / `cmd_air` if unmatched!
    """
    cfg = normalize_skills_commands(skills)
    a = M68KAsm(int(cmd_base))
    is_hybrid = hybrid_orig is not None
    slot_tag_mask = 0x80 if is_hybrid else 0x00

    ground_slots = [0, 1, 3, 4, 5, 6]
    spec_to_slot: dict[tuple[str, str], int] = {}
    slot_specs: list[tuple[str, str]] = []
    skill_slot: dict[str, int] = {}

    # Register non-desperation skills first (ascending length), desperation/super/phase2 LAST so longest/super wins $6B!
    desp_keys = [
        SKILL_ORDER[i] for i in ground_slots
        if cfg[SKILL_ORDER[i]].get("enabled", True)
        and (cfg[SKILL_ORDER[i]].get("require_low_hp", False) or cfg[SKILL_ORDER[i]].get("require_absorbed_dragon", False))
    ]
    norm_keys = [
        SKILL_ORDER[i] for i in ground_slots
        if cfg[SKILL_ORDER[i]].get("enabled", True)
        and not cfg[SKILL_ORDER[i]].get("require_low_hp", False)
        and not cfg[SKILL_ORDER[i]].get("require_absorbed_dragon", False)
    ]
    norm_keys.sort(key=lambda k: _motion_priority_len(_motion_spec_for_skill(cfg[k])))

    for k in norm_keys + desp_keys:
        sp = _motion_spec_for_skill(cfg[k])
        if sp not in spec_to_slot:
            slot_idx = len(slot_specs)
            assert slot_idx < 6, f"Ground command slot overflow: {slot_specs}"
            spec_to_slot[sp] = slot_idx
            slot_specs.append(sp)
        skill_slot[k] = spec_to_slot[sp]

    air_enabled = bool(cfg["air_barrage"].get("enabled", True))
    air_shares_slot5 = False
    air_spec: tuple[str, str] | None = None
    if air_enabled:
        air_spec = _motion_spec_for_skill(cfg["air_barrage"])
        if air_spec in spec_to_slot:
            skill_slot["air_barrage"] = spec_to_slot[air_spec]
        elif len(slot_specs) < 6:
            slot_idx = len(slot_specs)
            spec_to_slot[air_spec] = slot_idx
            slot_specs.append(air_spec)
            skill_slot["air_barrage"] = slot_idx
        else:
            air_shares_slot5 = True
            skill_slot["air_barrage"] = 5

    custom_tables: dict[str, bytes] = {}
    need_mash_any_ab = any(sp[0] == "mash_any_ab" for sp in slot_specs) or (
        air_shares_slot5 and air_spec is not None and air_spec[0] == "mash_any_ab"
    )

    def _emit_detector_call(slot_idx: int, spec: tuple[str, str]) -> None:
        kind, sid = spec
        a.movea_l_imm(1, slot_idx)
        if kind == "mash_any_ab":
            a.bsr("sub_mash_any_ab")
        elif kind == "btn_mash":
            rom_ptr = {"mash_a": 0x01EAEB, "mash_b": 0x01EAF2, "ab": 0x01EB00}[sid]
            a.movea_l_imm(2, rom_ptr)
            a.jsr_abs(FN_CMD_BTN_MASH)
        elif kind == "charge":
            lbl = f"tbl_chg_{sid}"
            custom_tables[lbl] = bytes(CMD_MOTION_BY_ID[sid]["seq"])
            a.movea_l_lbl(2, lbl)
            a.jsr_abs(FN_CMD_CHARGE)
        else:
            meta = CMD_MOTION_BY_ID[sid]
            if meta["rom_addr"] is not None:
                a.movea_l_imm(2, int(meta["rom_addr"]))
            else:
                lbl = f"tbl_dir_{sid}"
                custom_tables[lbl] = bytes(meta["seq"])
                a.movea_l_lbl(2, lbl)
            a.jsr_abs(FN_CMD_DIR_SEQ)

    # 1. Entry 1: mod_cmd_detect
    a.label("mod_cmd_detect")
    if is_hybrid:
        assert hybrid_orig is not None
        # First execute the fighter's authentic native command detector (dash + native specials)
        a.bsr("sub_call_orig_det")
        if slot_specs or air_enabled:
            a.movem_save(0xFFF8)  # save d0-d7/a0-a4
            a.bsr("sub_get_hybrid_buf")
            a.bsr("sub_swap_hybrid_state")
            a.emit_hex("11 6D 00 6B 00 0D")  # move.b $6B(a5), 13(a0)  (save native $6B)
            a.emit_hex("1B 68 00 0C 00 6B")  # move.b 12(a0), $6B(a5)  (load hybrid latch)
            a.emit_hex("2F 08")              # move.l a0, -(sp)
            limit = 5 if air_shares_slot5 else len(slot_specs)
            for si in range(limit):
                _emit_detector_call(si, slot_specs[si])
            if air_shares_slot5 and air_spec is not None:
                a.emit_hex("30 2D 00 9C B0 6D 00 44")
                a.bgt("det_air_slot5")
                _emit_detector_call(5, slot_specs[5])
                a.bra("det_hyb_fin")
                a.label("det_air_slot5")
                _emit_detector_call(5, air_spec)
                a.label("det_hyb_fin")
            a.emit_hex("20 5F")              # movea.l (sp)+, a0
            a.emit_hex("11 6D 00 6B 00 0C")  # move.b $6B(a5), 12(a0)  (save updated hybrid latch)
            a.emit_hex("1B 68 00 0D 00 6B")  # move.b 13(a0), $6B(a5)  (restore native $6B)
            a.bsr("sub_swap_hybrid_state")
            a.movem_rest(0x1FFF)  # restore d0-d7/a0-a4
        a.rts()

        # Hybrid helpers: trampoline to native cmd_det + per-seat buffer address + 12-byte state swap
        a.label("sub_call_orig_det")
        a.emit_bytes(bytes(hybrid_orig["det_bytes"]))
        a.jmp_abs(int(hybrid_orig["det_addr"]) + len(hybrid_orig["det_bytes"]))

        a.label("sub_get_hybrid_buf")
        a.emit_hex("30 0D")              # move.w a5, d0
        a.emit_hex("04 40 84 00")        # subi.w #$8400, d0
        a.emit_hex("EC 48")              # lsr.w #6, d0 (0x400 stride -> 0x10 stride!)
        a.emit_hex("02 40 00 30")        # andi.w #$0030, d0 (4 seats x 16B)
        a.movea_l_imm(0, HYBRID_WRAM_BASE)
        a.emit_hex("D0 C0")              # adda.w d0, a0
        a.rts()

        a.label("sub_swap_hybrid_state")
        a.emit_hex("43 ED 00 A8")        # lea $A8(a5), a1
        a.emit_hex("24 48")              # movea.l a0, a2
        a.emit_hex("74 05")              # moveq #5, d2
        a.label("hyb_sw1")
        a.emit_hex("10 11 12 12 12 C1 14 C0")
        a._branch(0x51CA, "hyb_sw1")     # dbra d2, hyb_sw1
        a.emit_hex("43 ED 00 B0")        # lea $B0(a5), a1
        a.emit_hex("74 05")              # moveq #5, d2
        a.label("hyb_sw2")
        a.emit_hex("10 11 12 12 12 C1 14 C0")
        a._branch(0x51CA, "hyb_sw2")     # dbra d2, hyb_sw2
        a.rts()
    else:
        a.movea_l_imm(1, 6); a.movea_l_imm(2, 0x01EAA4); a.jsr_abs(FN_CMD_DIR_SEQ)
        a.movea_l_imm(1, 7); a.movea_l_imm(2, 0x01EAA9); a.jsr_abs(FN_CMD_DIR_SEQ)

        limit = 5 if air_shares_slot5 else len(slot_specs)
        for si in range(limit):
            _emit_detector_call(si, slot_specs[si])
        if air_shares_slot5 and air_spec is not None:
            a.emit_hex("30 2D 00 9C B0 6D 00 44")
            a.bgt("det_air_slot5")
            _emit_detector_call(5, slot_specs[5])
            a.rts()
            a.label("det_air_slot5")
            _emit_detector_call(5, air_spec)
        a.rts()

    # 2. Single-slot Mash A/B helper
    if need_mash_any_ab:
        a.label("sub_mash_any_ab")
        a.emit_hex("28 09 06 04 00 01 D3 CD")
        a.emit_hex("12 29 00 B0 0C 01 00 05")
        a.bcc("mash_ab_hit")
        a.emit_hex("10 2D 00 74 02 00 00 50")
        a.emit_hex("08 01 00 00")
        a.bne("mash_ab_wait_rel")
        a.emit_hex("4A 00")
        a.bne("mash_ab_adv")
        a.bra("mash_ab_miss")
        a.label("mash_ab_wait_rel")
        a.emit_hex("4A 00")
        a.beq("mash_ab_adv")
        a.label("mash_ab_miss")
        a.emit_hex("06 29 00 01 00 A8 0C 29 00 0C 00 A8")
        a.bcs("mash_ab_ret")
        a.move_b_imm_a1(0, 0xA8)
        a.move_b_imm_a1(0, 0xB0)
        a.emit_hex("B8 2D 00 6B")
        a.bne("mash_ab_ret")
        a.move_b_imm_a5(0, 0x6B)
        a.label("mash_ab_ret")
        a.rts()
        a.label("mash_ab_adv")
        a.emit_hex("06 29 00 01 00 B0")
        a.move_b_imm_a1(0, 0xA8)
        a.rts()
        a.label("mash_ab_hit")
        a.move_b_imm_a1(0, 0xA8)
        a.move_b_imm_a1(0, 0xB0)
        a.emit_hex("1B 44 00 6B")
        a.rts()

    # 3. Unified per-skill entry stubs (custom SP cost + custom anim_id + $4C = slot_tag_mask | slot_idx -> State 0x21 / 0x22!)
    for si in ground_slots:
        k = SKILL_ORDER[si]
        sk = cfg[k]
        if not sk.get("enabled", True):
            continue
        a.label(f"enter_slot_{si}")
        sp_cost = int(sk.get("sp_cost", 0))
        if sp_cost > 0:
            a.move_w_imm_d(sp_cost, 0)
            a.jsr_abs(FN_SP_DEDUCT)
            a.emit_hex("4A 00")
            a.beq("cmd_ret_rts")
        if is_hybrid:
            a.bsr("sub_get_hybrid_buf")
            a.emit_hex("42 28 00 0C")  # clr.b 12(a0)
        a.move_b_imm_a5(slot_tag_mask | si, 0x4C)
        a.move_b_imm_a5(int(sk["anim_id"]) & 0xFF, 0x5F)
        a.move_b_imm_a5(0x21, 0x5D)
        a.clr_b_a5(0x10)
        a.clr_b_a5(0x6B)
        a.move_b_imm_a5(0x00, 0x6C)
        a.jmp_abs(FN_RESET_ANIM)

    if air_enabled:
        sk_air = cfg["air_barrage"]
        a.label("enter_slot_air")
        sp_cost = int(sk_air.get("sp_cost", 24))
        if sp_cost > 0:
            a.move_w_imm_d(sp_cost, 0)
            a.jsr_abs(FN_SP_DEDUCT)
            a.emit_hex("4A 00")
            a.beq("cmd_ret_rts")
        if is_hybrid:
            a.bsr("sub_get_hybrid_buf")
            a.emit_hex("42 28 00 0C")  # clr.b 12(a0)
        a.move_b_imm_a5(slot_tag_mask | 2, 0x4C)
        a.move_l_imm_a5(0x00040000, 0x48)
        a.move_b_imm_a5(int(sk_air["anim_id"]) & 0xFF, 0x5F)
        a.move_b_imm_a5(0x22, 0x5D)
        a.move_w_imm_a5(0x001C, 0x10)
        a.move_w_imm_a5(0xFFD0, 0x14)
        a.clr_b_a5(0x6B)
        a.move_b_imm_a5(0x00, 0x6C)
        a.jmp_abs(FN_RESET_ANIM)

    a.label("cmd_ret_rts")
    a.rts()

    def _emit_btn_jump(cmd_motion: str, cmd_button: str, target_lbl: str, uid: str) -> None:
        if cmd_motion == "ab":
            a.bra(target_lbl)
            return
        if cmd_button == "B":
            a.btst_b_a5(4, 0x73); a.beq(f"sb_{uid}"); a.bra(target_lbl); a.label(f"sb_{uid}")
        elif cmd_button == "A":
            a.btst_b_a5(6, 0x73); a.beq(f"sb_{uid}"); a.bra(target_lbl); a.label(f"sb_{uid}")
        elif cmd_button == "C":
            a.btst_b_a5(5, 0x73); a.beq(f"sb_{uid}"); a.bra(target_lbl); a.label(f"sb_{uid}")
        elif cmd_button == "A/B/C":
            a.btst_b_a5(4, 0x73); a.beq(f"sba_{uid}"); a.bra(target_lbl); a.label(f"sba_{uid}")
            a.btst_b_a5(5, 0x73); a.beq(f"sbc_{uid}"); a.bra(target_lbl); a.label(f"sbc_{uid}")
            a.btst_b_a5(6, 0x73); a.beq(f"sb_{uid}"); a.bra(target_lbl); a.label(f"sb_{uid}")
        else:
            a.btst_b_a5(4, 0x73); a.beq(f"sba_{uid}"); a.bra(target_lbl); a.label(f"sba_{uid}")
            a.btst_b_a5(6, 0x73); a.beq(f"sb_{uid}"); a.bra(target_lbl); a.label(f"sb_{uid}")

    # 4. Entry 2: mod_cmd_ground
    # Evaluate desperation/low-HP skills FIRST so Super wins when HP<=111 & SP>=sp_cost, else falls through!
    a.label("mod_cmd_ground")
    eval_order = [6, 4, 1, 5, 3, 0]
    eval_order.sort(
        key=lambda si: (
            0
            if (cfg[SKILL_ORDER[si]].get("require_absorbed_dragon", False) or cfg[SKILL_ORDER[si]].get("require_low_hp", False))
            else 1
        )
    )
    has_gnd_custom = any(cfg[SKILL_ORDER[si]].get("enabled", True) for si in eval_order)
    if is_hybrid:
        if has_gnd_custom:
            a.bsr("sub_get_hybrid_buf")
            a.emit_hex("4A 28 00 0C")  # tst.b 12(a0)
            a.beq("gnd_orig_fallthrough")
    for idx, si in enumerate(eval_order):
        k = SKILL_ORDER[si]
        sk = cfg[k]
        if not sk.get("enabled", True):
            continue
        next_lbl = f"gn_{idx}"
        cmd_id = skill_slot[k] + 1
        mot = sk["cmd_motion"]
        btn = sk["cmd_button"]
        beh = sk["behavior"]
        sp_cost = int(sk.get("sp_cost", 0))

        if is_hybrid:
            a.emit(0x0C28, cmd_id & 0xFF, 0x000C)  # cmpi.b #cmd_id, 12(a0)
        else:
            a.cmpi_b_a5(cmd_id, 0x6B)
        a.bne(next_lbl)
        if sk.get("require_low_hp", False):
            a.cmpi_w_a5(0x006F, 0x78)
            a.bgt(next_lbl)
            if sp_cost > 0:
                a.cmpi_w_a5(sp_cost, 0xB8)
                a.blt(next_lbl)
        if sk.get("require_absorbed_dragon", False):
            # Trigger ONLY while Hiei's absorbed Black Dragon Phase-2 aura (SUB_12 @ 0x00013FC8) is active in a5 + $100!
            a.emit_hex("4A 6D 01 04")                  # tst.w $104(a5)
            a.beq(next_lbl)
            a.emit_hex("0C AD 00 01 3F C8 01 00")      # cmpi.l #$00013FC8, $100(a5)
            a.bne(next_lbl)
        if beh in ("projectile_beam", "blink_assault"):
            a.emit_hex("22 4D D3 FC 00 00 01 00 4A 69 00 04")
            a.bne(next_lbl)
        if mot == "mash":
            a.emit_hex("10 2D 00 71 02 00 00 0F")
            a.bne(next_lbl)
        _emit_btn_jump(mot, btn, f"enter_slot_{si}", k)
        a.label(next_lbl)
    if is_hybrid:
        assert hybrid_orig is not None
        a.label("gnd_orig_fallthrough")
        a.emit_bytes(bytes(hybrid_orig["gnd_bytes"]))
        a.jmp_abs(int(hybrid_orig["gnd_addr"]) + len(hybrid_orig["gnd_bytes"]))
    else:
        a.rts()

    # 5. Entry 3: mod_cmd_air
    a.label("mod_cmd_air")
    if air_enabled:
        sk = cfg["air_barrage"]
        cmd_id = skill_slot["air_barrage"] + 1
        if is_hybrid:
            a.bsr("sub_get_hybrid_buf")
            a.emit(0x0C28, cmd_id & 0xFF, 0x000C)  # cmpi.b #cmd_id, 12(a0)
        else:
            a.cmpi_b_a5(cmd_id, 0x6B)
        a.bne("air_ret")
        a.emit_hex("30 2D 00 9C 90 7C 00 80 B0 6D 00 44")
        a.bgt("air_ret")
        a.emit_hex("22 4D D3 FC 00 00 01 00 4A 69 00 04")
        a.bne("air_ret")
        _emit_btn_jump(sk["cmd_motion"], sk["cmd_button"], "enter_slot_air", "air")
    a.label("air_ret")
    if is_hybrid:
        assert hybrid_orig is not None
        ab = bytes(hybrid_orig["air_bytes"])
        if ab[:2] == b"\x4E\x75":
            a.rts()
        else:
            a.emit_bytes(ab)
            a.jmp_abs(int(hybrid_orig["air_addr"]) + len(ab))
    else:
        a.rts()

    a.align_even()
    for lbl, payload in custom_tables.items():
        a.label(lbl)
        a.emit_bytes(payload)
    a.align_even()

    code, labels = a.link()
    assert len(code) <= 0x1000, f"Custom Command 68000 Engine exceeded 4KB limit: {len(code)}B"
    return code, labels
