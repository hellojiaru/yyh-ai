# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Authentic 11-Fighter Native ROM Special Move & 1994 FX Decoder + Runtime Patcher (v1.7.1).

100% Zero-Asset Compliance:
  - Decodes real 1994 Mega Drive native special move parameters (SP cost, Red-HP super threshold,
    dash/launch vx/vy, real ROM animations & melee hitboxes, real ROM projectile FX hitboxes &
    1994 FX sprites @ 0x000D8F1A + 0x00240000 + authentic Battle CRAM Lines 1/2/3 @ 0x0027FF68)
    STRICTLY IN VOLATILE RAM from the player's own CRC32-verified Official ROM
    (JP 71CEAC6F / BR FE3FB8EE / CN 3AFFA6CC).
  - Local project directories and exported `.yyhchar` packages NEVER store any vanilla ROM bytes
    or decoded 1994 FX images — only pure numeric JSON overrides (`native_move_overrides`).
  - Runtime `.yyhpatch` applies strictly in RAM, and isolates the 4 cross-fighter shared entry
    stubs (`0x18AC4`, `0x18ADC`, `0x18EA8`, `0x18EC0`) via per-fighter `$20(a5)` trampolines so
    modifying one fighter's native move NEVER affects any other fighter in the same match!
"""
from __future__ import annotations

import io
import struct
from typing import Any

import numpy as np
from PIL import Image

from .md_vdp import CANVAS_H, CANVAS_W, decode_cram_palette, indexed_to_rgba
from .mod_patcher import ROM_FIGHTER_SLOTS

# Official Mega Drive ROM Global Native FX Tables (verified bit-identical across JP / BR / CN)
ROM_FX_BANK_ADDR = 0x00240000
ROM_FX_META_ADDR = 0x000D8F1A
ROM_FX_META_END  = 0x000D92CA
ROM_FX_ANIM_ADDR = 0x000D92CA
ROM_FX_HBOX_ADDR = 0x000D9A3A
ROM_FX_HBOX_COUNT = 85
# 1994 Battle VDP CRAM Base Table (4 lines x 32B @ 0x27FF68 -> $FFE080..$FFE0FF):
# Color indices [1..5] of CRAM Line 1 (Fire/Red-Gold), Line 2 (Spirit/Black-Dragon Blue-Cyan),
# and Line 3 (Demon Plant/Shadow Emerald-Green) are shared across all battle FX!
ROM_BATTLE_CRAM_ADDR = 0x0027FF68

# Exact native special-move entries shared by 2 fighters (need per-fighter char_id trampoline when patched!)
SHARED_NATIVE_ENTRIES: dict[int, list[int]] = {
    0x018AC4: [0, 9],  # Air Rapid Punch Light (Genkai & Chu)
    0x018ADC: [0, 9],  # Air Rapid Punch Heavy (Genkai & Chu)
    0x018EA8: [3, 9],  # Ground Rapid Punch Light (Yusuke & Chu)
    0x018EC0: [3, 9],  # Ground Rapid Punch Heavy (Yusuke & Chu)
}

# Global FX Hitbox friendly names (0x000D9A3A indices — 100% verified against FX_ANIM 0x000D92CA!)
FX_HB_LABELS: dict[int, str] = {
    0: "灵丸 Lv1", 1: "灵丸 Lv2", 2: "灵丸 Lv3", 3: "灵丸 Lv4",
    4: "灵丸 Lv5·主帧", 5: "灵丸 Lv6·主帧", 6: "灵丸 Lv7·主帧", 7: "灵丸 Lv8·主帧",
    8: "灵丸 Lv5·闪烁帧", 9: "灵丸 Lv6·闪烁帧", 10: "灵丸 Lv7·闪烁帧", 11: "灵丸 Lv8·闪烁帧",
    12: "灵光弹·尾段弹", 13: "灵光弹·中段弹", 14: "灵光弹·初段弹",
    18: "魔界植物·绽放主击", 31: "魔界植物·破土初击",
    19: "蔷薇投掷·单朵",
    20: "蔷薇旋风·花瓣1", 21: "蔷薇旋风·花瓣2", 22: "蔷薇旋风·花瓣3",
    24: "次元地裂斩·段1", 25: "次元地裂斩·段2", 26: "次元地裂斩·段3",
    28: "灵力手里剑·帧1", 29: "灵力手里剑·帧2", 30: "灵力手里剑·帧3",
    32: "裂蹴红球波·轻1", 33: "裂蹴红球波·轻2", 34: "裂蹴红球波·中1", 35: "裂蹴红球波·中2",
    36: "裂蹴红球波·重1", 37: "裂蹴红球波·重2",
    38: "黑龙波·龙头(直行)", 39: "黑龙波·龙头(斜上)", 40: "黑龙波·龙头(正上)",
    41: "黑龙波·龙头(斜下)", 42: "黑龙波·龙头(正下)",
    54: "圣光气弹·主帧1", 55: "圣光气弹·主帧2",
    64: "妖气炼成弹 Lv1·帧1", 65: "妖气炼成弹 Lv1·帧2",
    66: "妖气炼成弹 Lv2·帧1", 67: "妖气炼成弹 Lv2·帧2",
    68: "妖气炼成弹 Lv3·帧1", 69: "妖气炼成弹 Lv3·帧2",
    80: "影之手·近咬", 81: "影之手·中咬", 82: "影之手·远咬1", 83: "影之手·远咬2",
}

# Decorative / body meta-sprite labels (no independent FX_HB attack header)
FX_DECO_META_LABELS: dict[int, str] = {
    43: "黑龙波·龙躯段1 (装饰尾)",
    44: "黑龙波·龙躯段2 (装饰尾)",
    45: "黑龙波·龙躯段3 (装饰尾)",
    46: "吸收黑龙·黑炎护体1",
    47: "吸收黑龙·黑炎护体2",
}

# Verified 11-Fighter Native Special Move Catalog (100% verified against 68000 State Jump Table 0x015A68,
# cmd_det motion tables 0x01E8D0/0x01E972, FX_ANIM 0x000D92CA, and CRAM 0x0027FF68!)
NATIVE_MOVE_SPECS: dict[int, list[dict[str, Any]]] = {
    # 0: 幻海 (Genkai)
    0: [
        {
            "id": "genkai_combo", "name": "灵光连打拳", "input": "连按 B×3 / A×3", "kind": "melee",
            "state_hex": "0x15",
            "desc": "原地高速灵光拳连打，B 键轻版 / A 键重版；连按攻击键可延长段数。",
            "mechanism_note": "原版 State 0x15：连打按键监测 ($72 bit 4..6)，持续连按可延长连打循环帧。",
            "variants": [
                {"key": "light", "label": "轻 (B)", "entry_addr": 0x018946, "anim_id": 160},
                {"key": "heavy", "label": "重 (A)", "entry_addr": 0x01895E, "anim_id": 161},
            ],
        },
        {
            "id": "genkai_upper", "name": "灵光上勾拳", "input": "↓↑ + B / A", "kind": "melee",
            "state_hex": "0x16",
            "desc": "升龙突进对空技，自带横向突进 vx 与升空初速 vy。",
            "mechanism_note": "原版 State 0x16：多段子状态升龙位移，支持微调 vx / vy 与 SP 消耗。",
            "variants": [
                {"key": "light", "label": "轻 (B)", "entry_addr": 0x01898E, "anim_id": 162},
                {"key": "heavy", "label": "重 (A)", "entry_addr": 0x0189AE, "anim_id": 163},
            ],
        },
        {
            "id": "genkai_reigun", "name": "灵丸 (8级蓄力波)", "input": "↓↘→ + A/B/C (可蓄力)", "kind": "projectile",
            "state_hex": "0x17", "cram_line": 2,
            "desc": "经典 8 档蓄力灵丸：按住攻击键对数递增威力，按 C 或拉后可取消；B 慢速(vx=4) / A 高速(vx=6)。",
            "mechanism_note": "原版 State 0x17：SUB_06 手部蓄力 + SUB_05 灵丸主体 (CRAM Line 2 蓝青灵光；Lv5~8 为主帧/闪烁帧交替动画)。",
            "variants": [
                {"key": "base", "label": "蓄力发射", "entry_addr": 0x0189E8, "anim_id": 164},
            ],
            "fx_hbs": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11],
            "fx_preview_metas": [14, 15, 16, 17, 18, 19, 20, 21, 4, 5, 6, 7],
        },
        {
            "id": "genkai_wave", "name": "灵光弹 (多发扇形散射)", "input": "↓↓ + B / A", "kind": "projectile",
            "state_hex": "0x18", "cram_line": 2,
            "desc": "向正前方分帧齐射扇形灵光弹幕！B 键轻版连发 3 发，A 键重版连发 6 发覆盖大范围。",
            "mechanism_note": "原版 State 0x18：在关键帧 3/5/7(轻3发) 或 3/5/7/9/11/13(重6发) 轮转 3 槽生成 SUB_01，扇形角速度 vy=[0,-3,+3,0,-5,+5]、vx=8 (CRAM Line 2 蓝青色)。",
            "variants": [
                {"key": "light", "label": "轻 (B·3发)", "entry_addr": 0x018A4C, "anim_id": 166},
                {"key": "heavy", "label": "重 (A·6发)", "entry_addr": 0x018A64, "anim_id": 167},
            ],
            "fx_hbs": [14, 13, 12],
            "fx_preview_metas": [3, 2, 1],
        },
        {
            "id": "genkai_super", "name": "修之拳 (红血乱舞超杀)", "input": "→↓→ + A (红血)", "kind": "super",
            "is_super": True, "hp_check_addr": 0x016302, "state_hex": "0x19",
            "desc": "幻海终极冲刺乱舞超杀！原版需血量 ≤ 50% (111 HP) 且消耗 200 SP，命中确认后自动衔接重上勾拳收尾。",
            "mechanism_note": "原版 State 0x19：高速冲锋检测命中标志 ($89 bit 0)，命中切入全套乱舞并在收尾自动调用 0x189AE 重灵光上勾拳击飞。",
            "variants": [
                {"key": "super", "label": "超杀 (A)", "entry_addr": 0x018A92, "anim_id": 170},
            ],
        },
        {
            "id": "genkai_air_combo", "name": "空中灵光连打拳", "input": "空中 连按 B×3 / A×3", "kind": "melee",
            "is_air": True, "state_hex": "0x02",
            "desc": "跳跃中发动的滞空连打拳，适合空中压制与连段收尾（与酎共享入口，补丁自动通过角色 ID 隔离）。",
            "mechanism_note": "原版 State 0x02：空中多段攻击动作，补丁修改耗蓝时自动生成 $20(a5) 角色隔离跳板。",
            "variants": [
                {"key": "light", "label": "轻 (B)", "entry_addr": 0x018AC4, "anim_id": 172},
                {"key": "heavy", "label": "重 (A)", "entry_addr": 0x018ADC, "anim_id": 173},
            ],
        },
        {
            "id": "genkai_air_upper", "name": "空中灵光上勾拳", "input": "空中 ↓↑ + B / A", "kind": "melee",
            "is_air": True, "state_hex": "0x16",
            "desc": "空中二段升空追击技，可微调空中突进 vx 与升空速度 vy。",
            "mechanism_note": "原版 State 0x16 空中版：跳跃中再次触发升龙上勾拳位移。",
            "variants": [
                {"key": "light", "label": "轻 (B)", "entry_addr": 0x018B06, "anim_id": 174},
                {"key": "heavy", "label": "重 (A)", "entry_addr": 0x018B28, "anim_id": 175},
            ],
        },
    ],
    # 1: 藏马 (Kurama)
    1: [
        {
            "id": "kurama_whip", "name": "蔷薇旋风 (6花瓣螺旋)", "input": "↓↑ + B / A", "kind": "projectile",
            "state_hex": "0x1C", "cram_line": 1,
            "desc": "向前上方连续放出 6 枚呈正弦螺旋升空的蔷薇花瓣，兼具对空封锁与压制能力。",
            "mechanism_note": "原版 State 0x1C：分帧连发 6 枚 SUB_04 螺旋花瓣，每帧查 $34000 正弦表摆动上升 (FX_ANIM #11 / HB 20..22)。",
            "variants": [
                {"key": "light", "label": "轻 (B)", "entry_addr": 0x018BA4, "anim_id": 160},
                {"key": "heavy", "label": "重 (A)", "entry_addr": 0x018BBC, "anim_id": 161},
            ],
            "fx_hbs": [20, 21, 22],
            "fx_preview_metas": [27, 28, 29],
        },
        {
            "id": "kurama_dash", "name": "蔷薇投掷", "input": "↓↘→ + B / A", "kind": "projectile",
            "state_hex": "0x1B", "cram_line": 1,
            "desc": "中远距离高速直线飞掷锐利红蔷薇，B/A 控制飞行速度 vx。",
            "mechanism_note": "原版 State 0x1B：生成 SUB_03 玫瑰投射物 (FX_ANIM #10 / HB 19)，使用角色当前调色板行红玫瑰配色。",
            "variants": [
                {"key": "light", "label": "轻 (B)", "entry_addr": 0x018BEA, "anim_id": 162},
                {"key": "heavy", "label": "重 (A)", "entry_addr": 0x018C04, "anim_id": 162},
            ],
            "fx_hbs": [19],
            "fx_preview_metas": [26],
        },
        {
            "id": "kurama_spin", "name": "风华圆舞阵", "input": "A+B", "kind": "melee",
            "state_hex": "0x03",
            "desc": "以自身为中心旋转蔷薇花瓣形成护身反击气场，击飞近身对手。",
            "mechanism_note": "原版 State 0x03：角色本体动画 #165 全方位近身判定，伴随 $1FCE8 飘落花瓣粒子。",
            "variants": [
                {"key": "base", "label": "发动", "entry_addr": 0x018B7A, "anim_id": 165},
            ],
        },
        {
            "id": "kurama_plant", "name": "魔界植物召唤", "input": "↓↓ + C / B / A", "kind": "projectile",
            "state_hex": "0x1A", "cram_line": 3,
            "desc": "在近(C)/中(B)/远(A)三段地面定点召唤魔界食妖植物破土绽放。",
            "mechanism_note": "原版 State 0x1A：生成 SUB_02 地面定点召唤物 (CRAM Line 3 翠绿魔界色，FX_ANIM #9 / 破土 HB 31 + 绽放 HB 18)。",
            "variants": [
                {"key": "near", "label": "近 (C)", "entry_addr": 0x018C36, "anim_id": 163},
                {"key": "mid", "label": "中 (B)", "entry_addr": 0x018C4E, "anim_id": 163},
                {"key": "far", "label": "远 (A)", "entry_addr": 0x018C66, "anim_id": 163},
            ],
            "fx_hbs": [31, 18],
            "fx_preview_metas": [24, 25],
        },
        {
            "id": "kurama_super", "name": "妖狐变身 · 狂乱连舞 (红血超杀)", "input": "↓→↓ + A (红血)", "kind": "super",
            "is_super": True, "hp_check_addr": 0x016676, "state_hex": "0x1D",
            "desc": "藏马终极冲刺乱舞超杀，冲锋命中确认后触发多段高伤爆发。",
            "mechanism_note": "原版 State 0x1D：高速突进监测命中确认 ($89 bit 0)，未命中收招、命中切入终结连段。",
            "variants": [
                {"key": "super", "label": "超杀 (A)", "entry_addr": 0x018C96, "anim_id": 166},
            ],
        },
    ],
    # 2: 桑原 (Kuwabara)
    2: [
        {
            "id": "kuwa_slash", "name": "灵剑连斩 (三形态)", "input": "A+B / 方向+A+B", "kind": "melee",
            "state_hex": "0x03",
            "desc": "伸长灵剑进行上/中/下三向大范围斩击。",
            "mechanism_note": "原版 State 0x03：角色本体动画 #160~#162 超长灵剑近身判定。",
            "variants": [
                {"key": "v1", "label": "形态1", "entry_addr": 0x018CC0, "anim_id": 160},
                {"key": "v2", "label": "形态2", "entry_addr": 0x018CEA, "anim_id": 161},
                {"key": "v3", "label": "形态3", "entry_addr": 0x018D14, "anim_id": 162},
            ],
        },
        {
            "id": "kuwa_shuriken", "name": "次元刀 · 地裂斩 (近/中/远)", "input": "↓↓ + C / B / A", "kind": "projectile",
            "state_hex": "0x1E", "cram_line": 2,
            "desc": "在近(C)/中(B)/远(A)三段地面定点撕裂次元喷发出灵剑光柱！",
            "mechanism_note": "原版 State 0x1E：生成 SUB_02 地面次元剑喷发对象 (CRAM Line 2 蓝青色，FX_ANIM #12 / HB 24..26)。",
            "variants": [
                {"key": "c", "label": "近 (C)", "entry_addr": 0x018D3E, "anim_id": 166},
                {"key": "b", "label": "中 (B)", "entry_addr": 0x018D56, "anim_id": 166},
                {"key": "a", "label": "远 (A)", "entry_addr": 0x018D6E, "anim_id": 166},
            ],
            "fx_hbs": [24, 25, 26],
            "fx_preview_metas": [34, 35, 36],
        },
        {
            "id": "kuwa_upper", "name": "灵剑突刺冲锋", "input": "↓↘→ + B / A", "kind": "melee",
            "state_hex": "0x1F",
            "desc": "持灵剑高速向前突进贯穿对手，命中后切入追击斩击。",
            "mechanism_note": "原版 State 0x1F：冲锋段监测命中确认 ($89 bit 0) 触发收尾剑击，支持调整冲刺速度 vx。",
            "variants": [
                {"key": "light", "label": "轻 (B)", "entry_addr": 0x018D9E, "anim_id": 164},
                {"key": "heavy", "label": "重 (A)", "entry_addr": 0x018DB6, "anim_id": 165},
            ],
        },
        {
            "id": "kuwa_thrust", "name": "灵力手里剑 (三向齐射)", "input": "↓↑ + B / A", "kind": "projectile",
            "state_hex": "0x20", "cram_line": 1,
            "desc": "一次性向前方上/中/下三向齐射旋转灵力手里剑，B/A 控制飞行速度 vx。",
            "mechanism_note": "原版 State 0x20：连续 3 帧生成 3 枚 SUB_01 手里剑，vy=[0,-3,+3] 扇形飞出 (CRAM Line 1 金红色，FX_ANIM #13 / HB 28..30)。",
            "variants": [
                {"key": "light", "label": "轻 (B)", "entry_addr": 0x018DE0, "anim_id": 168},
                {"key": "heavy", "label": "重 (A)", "entry_addr": 0x018E00, "anim_id": 168},
            ],
            "fx_hbs": [28, 29, 30],
            "fx_preview_metas": [30, 31, 32],
        },
        {
            "id": "kuwa_air", "name": "空中灵剑回旋斩", "input": "空中 A+B", "kind": "melee",
            "is_air": True, "state_hex": "0x02",
            "desc": "跳跃中挥舞大范围灵剑横扫空中。",
            "mechanism_note": "原版 State 0x02：空中大判定范围本体斩击。",
            "variants": [
                {"key": "air", "label": "空中", "entry_addr": 0x018E36, "anim_id": 163},
            ],
        },
        {
            "id": "kuwa_super", "name": "次元刀 · 大斩 (红血超杀)", "input": "↓↓→ + A (红血)", "kind": "super",
            "is_super": True, "hp_check_addr": 0x016974, "state_hex": "0x03",
            "desc": "桑原终极次元刀连斩超必杀，大范围破防威力惊人。",
            "mechanism_note": "原版 State 0x03：动作 #170 超大范围高伤本体斩击超杀。",
            "variants": [
                {"key": "super", "label": "超杀 (A)", "entry_addr": 0x018E60, "anim_id": 170},
            ],
        },
    ],
    # 3: 浦饭幽助 (Yusuke)
    3: [
        {
            "id": "yusuke_combo", "name": "百裂拳连打", "input": "连按 B×3 / A×3", "kind": "melee",
            "state_hex": "0x15",
            "desc": "幽助招牌近身高速拳连打，B 键轻版 / A 键重版（与酎共享入口，自动隔离）。",
            "mechanism_note": "原版 State 0x15：连按攻击键延长连打段数，补丁修改耗蓝时自动生成角色隔离跳板。",
            "variants": [
                {"key": "light", "label": "轻 (B)", "entry_addr": 0x018EA8, "anim_id": 160},
                {"key": "heavy", "label": "重 (A)", "entry_addr": 0x018EC0, "anim_id": 161},
            ],
        },
        {
            "id": "yusuke_shotgun", "name": "灵光霰弹 (Shotgun)", "input": "↓↓ + A/B/C (可连打延长)", "kind": "melee",
            "state_hex": "0x21",
            "desc": "中近距离向前方倾泻连环灵光霰弹爆裂！持续连按攻击键可大幅延长段数。",
            "mechanism_note": "原版 State 0x21：霰弹特效直接内置于幽助动画 #166 帧内（非外部子对象）；在关键帧 3/5/7/11/13 检测连打，停按则提前跳入收招帧。",
            "variants": [
                {"key": "base", "label": "齐射", "entry_addr": 0x018EF0, "anim_id": 166},
            ],
        },
        {
            "id": "yusuke_reigun", "name": "灵丸 (8级蓄力波)", "input": "↓↘→ + A/B/C (可蓄力)", "kind": "projectile",
            "state_hex": "0x17", "cram_line": 2,
            "desc": "主角招牌 8 档蓄力灵丸，按住蓄力、按 C/拉后可取消，B/A 控制飞行速度。",
            "mechanism_note": "原版 State 0x17：与幻海共用 8 级对数蓄力状态机 (SUB_06 + SUB_05 + SUB_07，CRAM Line 2 蓝青色，Lv5~8 交替闪烁)。",
            "variants": [
                {"key": "base", "label": "蓄力发射", "entry_addr": 0x018F1E, "anim_id": 164},
            ],
            "fx_hbs": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11],
            "fx_preview_metas": [14, 15, 16, 17, 18, 19, 20, 21, 4, 5, 6, 7],
        },
        {
            "id": "yusuke_air_reigun", "name": "空中灵丸", "input": "空中 ↓↘→ + B / A", "kind": "projectile",
            "is_air": True, "state_hex": "0x22", "cram_line": 2,
            "desc": "跳跃中向前方直发灵丸压制对手。",
            "mechanism_note": "原版 State 0x22：空中关键帧 #2 生成 SUB_05 灵丸 + SUB_07 枪口闪光 (CRAM Line 2 蓝青色)。",
            "variants": [
                {"key": "light", "label": "轻 (B)", "entry_addr": 0x018F82, "anim_id": 172},
                {"key": "heavy", "label": "重 (A)", "entry_addr": 0x018F9C, "anim_id": 172},
            ],
            "fx_hbs": [0, 1, 2, 3],
            "fx_preview_metas": [14, 15, 16, 17],
        },
        {
            "id": "yusuke_super", "name": "灵光波动乱舞 (红血超杀)", "input": "→↓→ + A (红血)", "kind": "super",
            "is_super": True, "hp_check_addr": 0x016CAC, "state_hex": "0x23→0x24",
            "desc": "高速冲刺命中确认乱舞，收尾自动切入满威力灵丸轰飞终结！原版需红血 ≤ 111 HP。",
            "mechanism_note": "原版 State 0x23→0x24：冲锋命中确认 ($89 bit 0) 触发连舞，终段调用 0x1900C 自动射出一发高威力灵丸收尾。",
            "variants": [
                {"key": "super", "label": "超杀 (A)", "entry_addr": 0x018FDA, "anim_id": 170},
            ],
        },
    ],
    # 4: 飞影 (Hiei)
    4: [
        {
            "id": "hiei_dash", "name": "残像疾步 (四连前)", "input": "→→→→", "kind": "utility",
            "state_hex": "0x25",
            "desc": "超高速残像滑行后瞬间前移 +64px 切入斩击，可调整突进速度 vx。",
            "mechanism_note": "原版 State 0x25：滑行结束后强制坐标前跃 ±64px 并自动衔接 0x19092 斩击。",
            "variants": [
                {"key": "base", "label": "发动", "entry_addr": 0x01904E, "anim_id": 160},
            ],
        },
        {
            "id": "hiei_sword", "name": "邪王炎杀剑", "input": "A+B", "kind": "melee",
            "state_hex": "0x03",
            "desc": "以炎杀火焰包裹佩剑进行高速多段斩击。",
            "mechanism_note": "原版 State 0x03：角色本体动画 #162 高伤近身炎剑连斩。",
            "variants": [
                {"key": "base", "label": "发动", "entry_addr": 0x0190A8, "anim_id": 162},
            ],
        },
        {
            "id": "hiei_rengoku", "name": "炼狱焦", "input": "↓↘→ + B / A", "kind": "melee",
            "state_hex": "0x26/0x27",
            "desc": "以双拳缠绕炼狱黑炎向前突袭连打，轻/重版对应独立状态机与段数。",
            "mechanism_note": "原版 State 0x26(轻) / 0x27(重)：分阶段关键帧冲锋位移与爆炎连拳。",
            "variants": [
                {"key": "light", "label": "轻 (B)", "entry_addr": 0x0190D2, "anim_id": 164},
                {"key": "heavy", "label": "重 (A)", "entry_addr": 0x0190F0, "anim_id": 165},
            ],
        },
        {
            "id": "hiei_iai", "name": "居合挑空跃击", "input": "↓↓ + B / A (空中按A/B派生)", "kind": "melee",
            "state_hex": "0x2C",
            "desc": "瞬身跃起高空并可左右微调，空中按 A/B 派生俯冲斩，命中或被防自动弹回高空！",
            "mechanism_note": "原版 State 0x2C：跃空期间响应方向键微调，按 A/B 切入俯冲斩 #174，命中/被防 ($89 bit 0/3) 后自动反弹升空。",
            "variants": [
                {"key": "light", "label": "轻 (B)", "entry_addr": 0x01911A, "anim_id": 168},
                {"key": "heavy", "label": "重 (A)", "entry_addr": 0x01913C, "anim_id": 168},
            ],
        },
        {
            "id": "hiei_air", "name": "空中邪王斩击", "input": "空中 ↓↘→ + B / A", "kind": "melee",
            "is_air": True, "state_hex": "0x28",
            "desc": "空中多段高速斩击压制技，轻/重版连段数不同。",
            "mechanism_note": "原版 State 0x28：空中滞空连斩压制。",
            "variants": [
                {"key": "light", "label": "轻 (B)", "entry_addr": 0x0191D4, "anim_id": 172},
                {"key": "heavy", "label": "重 (A)", "entry_addr": 0x0191EC, "anim_id": 173},
            ],
        },
        {
            "id": "hiei_dragon", "name": "邪王炎杀黑龙波 (红血超杀)", "input": "↓→↓→ + A/B (红血)", "kind": "super",
            "is_super": True, "hp_check_addr": 0x016F9C, "state_hex": "0x29→2A→2B", "cram_line": 2,
            "desc": "全作巅峰机制超杀！龙头+7节龙身可由十字键自由拐弯，拐回自身更可「吃黑龙」进入 2x 攻击霸体黑炎形态！",
            "mechanism_note": "原版 State 0x29→2A→2B：龙头 SUB_11 (FX_HB 38..42, dmg 88) + 32帧环形缓冲 (0xFFFF7000) 驱动 7 节龙身 (meta 43..45, CRAM Line 2 黑底蓝青炎)；撞回飞影触发 SUB_12 吃龙 buff (满SP/强化物理表 0x15946/2x攻/霸体)。",
            "variants": [
                {"key": "super", "label": "黑龙波", "entry_addr": 0x019190, "anim_id": 166},
            ],
            "fx_hbs": [38, 39, 40, 41, 42],
            "fx_preview_metas": [38, 39, 40, 41, 42, 43, 44, 45, 46],
        },
    ],
    # 5: 仙水 (Sensui)
    5: [
        {
            "id": "sensui_kick", "name": "裂蹴拳连踢", "input": "A+B (可连按推进)", "kind": "melee",
            "state_hex": "0x2D",
            "desc": "仙水标志性的高频多段脚技压制，连按攻击键可持续向前推进连踢。",
            "mechanism_note": "原版 State 0x2D：连打推进多段踢击。",
            "variants": [
                {"key": "base", "label": "发动", "entry_addr": 0x019216, "anim_id": 168},
            ],
        },
        {
            "id": "sensui_redball", "name": "气钢当身反击架势", "input": "↓↓ + B / A", "kind": "melee",
            "state_hex": "0x2E",
            "desc": "摆出防御架势等待对手攻击，受击瞬间立即触发高速当身反击！",
            "mechanism_note": "原版 State 0x2E：架势中监测受击标志 ($89 bit 2)，一旦被击中立即切入反击入口 0x1926A/2AE。",
            "variants": [
                {"key": "light", "label": "轻 (B)", "entry_addr": 0x019240, "anim_id": 164},
                {"key": "heavy", "label": "重 (A)", "entry_addr": 0x019284, "anim_id": 166},
            ],
        },
        {
            "id": "sensui_shien", "name": "裂蹴红球波 (可踢浮空球)", "input": "↓↘→ + A / B / C", "kind": "projectile",
            "state_hex": "0x2F", "cram_line": 1,
            "desc": "召唤一颗悬浮在身前的能量红球，仙水亲自出脚即可将其按 4 种角度高速踢射！",
            "mechanism_note": "原版 State 0x2F：生成 SUB_13 浮空红球 ($6E+0x10 允许友方自击，CRAM Line 1 红金，FX_ANIM #20..22 / HB 32..37)，被踢后以 8.0 px/f 爆射。",
            "variants": [
                {"key": "a", "label": "A 键", "entry_addr": 0x0192C8, "anim_id": 160},
                {"key": "b", "label": "B 键", "entry_addr": 0x0192F6, "anim_id": 161},
                {"key": "c", "label": "C 键", "entry_addr": 0x019324, "anim_id": 162},
            ],
            "fx_hbs": [32, 33, 34, 35, 36, 37],
            "fx_preview_metas": [2, 3],
        },
        {
            "id": "sensui_air", "name": "空中裂蹴红球波", "input": "空中 ↓↘→ + A/B/C", "kind": "projectile",
            "is_air": True, "state_hex": "0x30", "cram_line": 1,
            "desc": "跳跃中在空中放出可踢浮空红球封锁空间。",
            "mechanism_note": "原版 State 0x30：空中版 SUB_13 可踢红球 (CRAM Line 1 红金色，FX_HB 32..37)。",
            "variants": [
                {"key": "air", "label": "空中", "entry_addr": 0x019364, "anim_id": 172},
            ],
            "fx_hbs": [32, 33],
            "fx_preview_metas": [2, 3],
        },
        {
            "id": "sensui_super", "name": "圣光气弹 (可控弧线红血超杀)", "input": "↓↓→ + A/B/C (红血)", "kind": "super",
            "is_super": True, "hp_check_addr": 0x01728A, "state_hex": "0x31→0x32", "cram_line": 1,
            "desc": "召唤巨型圣光气能量球踢出，飞行中按 ↑/↓ 可实时拐弯制导追击对手！",
            "mechanism_note": "原版 State 0x31→0x32：先放 SUB_15 星芒前摇，再放 SUB_14 巨型圣光球 (CRAM Line 1 金红，FX_ANIM #25 / HB 54..55, dmg 64)，飞行中响应 ↑/↓ 施加 ±0.25 px/f² 垂直加速度。",
            "variants": [
                {"key": "a", "label": "A 键", "entry_addr": 0x0193A4, "anim_id": 163},
                {"key": "b", "label": "B 键", "entry_addr": 0x0193BC, "anim_id": 163},
                {"key": "c", "label": "C 键", "entry_addr": 0x0193D4, "anim_id": 163},
            ],
            "fx_hbs": [54, 55],
            "fx_preview_metas": [7, 8],
        },
    ],
    # 6: 阵 (Jin)
    6: [
        {
            "id": "jin_fly", "name": "驭风升空 / 空中急降", "input": "↑↑ / 空中 ↓↓", "kind": "utility",
            "state_hex": "0x33/0x34",
            "desc": "阵专属的风之力浮空升降机动，可微调上升与俯冲速度 vy。",
            "mechanism_note": "原版 State 0x33(垂直悬停上升) / 0x34(空中高速急降)。",
            "variants": [
                {"key": "up", "label": "升空", "entry_addr": 0x019474, "anim_id": 172},
                {"key": "down", "label": "急降", "entry_addr": 0x0194AA, "anim_id": 173},
            ],
        },
        {
            "id": "jin_shura", "name": "修罗旋风拳", "input": "↓↘→ + B / A (地/空)", "kind": "melee",
            "state_hex": "0x35/0x36",
            "desc": "双臂卷起烈风高速冲拳，命中确认后展开多段旋风钻击。",
            "mechanism_note": "原版 State 0x35(地) / 0x36(空)：冲锋命中确认 ($89 bit 0) 触发旋风连打。",
            "variants": [
                {"key": "light", "label": "轻 (B)", "entry_addr": 0x019518, "anim_id": 160},
                {"key": "heavy", "label": "重 (A)", "entry_addr": 0x019542, "anim_id": 162},
            ],
        },
        {
            "id": "jin_double", "name": "双重修罗旋风拳", "input": "↓↑ + B / A", "kind": "melee",
            "state_hex": "0x37",
            "desc": "多段连击强力双手旋风拳，适合连段终结。",
            "mechanism_note": "原版 State 0x37：高输出原地/突进双手旋风连打。",
            "variants": [
                {"key": "light", "label": "轻 (B)", "entry_addr": 0x01959A, "anim_id": 164},
                {"key": "heavy", "label": "重 (A)", "entry_addr": 0x0195B2, "anim_id": 165},
            ],
        },
        {
            "id": "jin_super", "name": "暴风龙卷超杀 (红血)", "input": "↓↓ + A/B (红血)", "kind": "super",
            "is_super": True, "hp_check_addr": 0x0176A4, "state_hex": "0x38",
            "desc": "化身为长达 256 帧的可移动超级龙卷风席卷全场！注意持续旋转超过 128 帧会头晕硬直。",
            "mechanism_note": "原版 State 0x38：动作 #168 本体全包龙卷风，按 ←/→ 自由移动，累计旋转 > 128f 后触发头晕状态 0x18682。",
            "variants": [
                {"key": "super", "label": "超杀", "entry_addr": 0x01956C, "anim_id": 168},
            ],
        },
    ],
    # 7: 树 (Itsuki)
    7: [
        {
            "id": "itsuki_slide", "name": "弧线影滑踢", "input": "↓↘→ + B / A", "kind": "melee",
            "state_hex": "0x39",
            "desc": "贴地高速滑铲突袭，命中与落空会触发不同落地姿态。",
            "mechanism_note": "原版 State 0x39：高速弧线滑踢，按命中状态切换收招动作。",
            "variants": [
                {"key": "light", "label": "轻 (B)", "entry_addr": 0x0195FA, "anim_id": 160},
                {"key": "heavy", "label": "重 (A)", "entry_addr": 0x019624, "anim_id": 160},
            ],
        },
        {
            "id": "itsuki_tele", "name": "亚空间瞬移 (左/中/右)", "input": "↓↑ + C / B / A", "kind": "utility",
            "state_hex": "0x3A",
            "desc": "瞬间切入亚空间并精准现身于屏幕左/中/右三处落点。",
            "mechanism_note": "原版 State 0x3A：无敌消失后按 C/B/A 重置世界坐标 X。",
            "variants": [
                {"key": "c", "label": "左 (C)", "entry_addr": 0x019676, "anim_id": 164},
                {"key": "b", "label": "中 (B)", "entry_addr": 0x01968E, "anim_id": 164},
                {"key": "a", "label": "右 (A)", "entry_addr": 0x0196A6, "anim_id": 164},
            ],
        },
        {
            "id": "itsuki_hand", "name": "暗抚 · 远程遥控影之手", "input": "↓↓ + C / B / A (十字键操控+A咬击)", "kind": "projectile",
            "state_hex": "0x3B→0x3C", "cram_line": 3,
            "desc": "从异次元裂隙伸出可自由遥控飞行的里男之手，十字键追踪+按 A 咬击，持续耗蓝。",
            "mechanism_note": "原版 State 0x3B→0x3C：双子对象联动 (SUB_09 传送门 + SUB_10 可遥控魔手，CRAM Line 3 翠绿暗影，FX_HB 80..83)，本尊滞留期间持续扣除 SP。",
            "variants": [
                {"key": "c", "label": "近 (C)", "entry_addr": 0x0196D6, "anim_id": 166},
                {"key": "b", "label": "中 (B)", "entry_addr": 0x0196EE, "anim_id": 166},
                {"key": "a", "label": "远 (A)", "entry_addr": 0x019706, "anim_id": 166},
            ],
            "fx_hbs": [80, 81, 82, 83],
            "fx_preview_metas": [50, 51, 52, 53],
        },
        {
            "id": "itsuki_air", "name": "空中影爪急袭", "input": "空中 ↓↘→ + B / A", "kind": "melee",
            "is_air": True, "state_hex": "0x45",
            "desc": "从空中斜向高速俯冲袭击地面目标，命中后弹跳脱离。",
            "mechanism_note": "原版 State 0x45：与酎空中飞踢共用的弹跳急降突袭状态机。",
            "variants": [
                {"key": "light", "label": "轻 (B)", "entry_addr": 0x019736, "anim_id": 174},
                {"key": "heavy", "label": "重 (A)", "entry_addr": 0x01975E, "anim_id": 175},
            ],
        },
        {
            "id": "itsuki_super", "name": "里男空间 · 全屏时停 (红血超杀)", "input": "A+B (红血)", "kind": "super",
            "is_super": True, "hp_check_addr": 0x0179F2, "state_hex": "0x3D",
            "desc": "全作唯一全屏时间停止超杀！瞬间冻结场上所有敌方角色长达 255 帧（约 4.25 秒）。",
            "mechanism_note": "原版 State 0x3D：生成时停遮罩对象 0x15094，并向所有敌方角色写入 $69 = 0xFF 冻帧锁定计时器！",
            "variants": [
                {"key": "super", "label": "时停超杀", "entry_addr": 0x019798, "anim_id": 170},
            ],
        },
    ],
    # 8: 户愚吕兄 (Elder Toguro)
    8: [
        {
            "id": "etog_spike", "name": "放射骨刃护体", "input": "A+B", "kind": "melee",
            "state_hex": "0x03",
            "desc": "周身瞬间刺出尖锐骨刃全方位反击近身敌人。",
            "mechanism_note": "原版 State 0x03：本体动画 #160 周身多段刺击判定。",
            "variants": [
                {"key": "base", "label": "发动", "entry_addr": 0x0197C2, "anim_id": 160},
            ],
        },
        {
            "id": "etog_morph", "name": "触手变形突刺 (近/中/远)", "input": "↓↓ + C / B / A", "kind": "melee",
            "state_hex": "0x03",
            "desc": "手臂变形为长鞭利刃进行近/中/远三距离穿透打击。",
            "mechanism_note": "原版 State 0x03：分别调用动画 #161/#162/#163 三段超长伸展判定。",
            "variants": [
                {"key": "c", "label": "近 (C)", "entry_addr": 0x0197EC, "anim_id": 161},
                {"key": "b", "label": "中 (B)", "entry_addr": 0x019804, "anim_id": 162},
                {"key": "a", "label": "远 (A)", "entry_addr": 0x01981C, "anim_id": 163},
            ],
        },
        {
            "id": "etog_dash", "name": "浮空变形剑突袭 (可上下操控)", "input": "↓↘→ + B / A (地/空)", "kind": "melee",
            "state_hex": "0x3E",
            "desc": "化作高速长剑贯穿突进，飞行中按 ↑/↓ 可实时上下微调高度！",
            "mechanism_note": "原版 State 0x3E：水平突进期间响应 ↑/↓ 调整高度，地面空中通用。",
            "variants": [
                {"key": "light", "label": "轻 (B)", "entry_addr": 0x019846, "anim_id": 164},
                {"key": "heavy", "label": "重 (A)", "entry_addr": 0x019860, "anim_id": 164},
            ],
        },
        {
            "id": "etog_burrow", "name": "诱饵分身瞬移 (绕背)", "input": "↓↑ + C / B / A", "kind": "utility",
            "state_hex": "0x3F",
            "desc": "原地留下真角色实体分身吸引火力，本尊瞬间绕至 48/112/176px 后方并自动转身！",
            "mechanism_note": "原版 State 0x3F：生成复用本体瓦片库 ($1E0000) 的实体诱饵分身 SUB_16，本尊瞬移并翻转朝向 $61。",
            "variants": [
                {"key": "c", "label": "近 (C·48px)", "entry_addr": 0x019896, "anim_id": 167},
                {"key": "b", "label": "中 (B·112px)", "entry_addr": 0x0198B0, "anim_id": 167},
                {"key": "a", "label": "远 (A·176px)", "entry_addr": 0x0198CA, "anim_id": 167},
            ],
        },
        {
            "id": "etog_super", "name": "旋风电锯刀轮 (红血超杀)", "input": "→↓→↓ + A (红血)", "kind": "super",
            "is_super": True, "hp_check_addr": 0x017D48, "state_hex": "0x40",
            "desc": "化身长达 128 帧的可控方向高速旋转刀轮碾压全场！",
            "mechanism_note": "原版 State 0x40：128 帧可控移动多段电锯超杀。",
            "variants": [
                {"key": "super", "label": "超杀 (A)", "entry_addr": 0x0198FC, "anim_id": 172},
            ],
        },
    ],
    # 9: 酎 (Chu)
    9: [
        {
            "id": "chu_combo", "name": "醉拳连打", "input": "连按 B×3 / A×3", "kind": "melee",
            "state_hex": "0x15",
            "desc": "借酒劲打出的近身高频醉拳连击（与幽助共享入口，自动隔离）。",
            "mechanism_note": "原版 State 0x15：连按按键延长段数，修改耗蓝自动生成角色隔离跳板。",
            "variants": [
                {"key": "light", "label": "轻 (B)", "entry_addr": 0x018EA8, "anim_id": 160},
                {"key": "heavy", "label": "重 (A)", "entry_addr": 0x018EC0, "anim_id": 161},
            ],
        },
        {
            "id": "chu_dash", "name": "醉步铁山靠", "input": "A+B", "kind": "melee",
            "state_hex": "0x41",
            "desc": "豪迈冲撞重击，命中确认后击飞对手，可调整冲锋速度 vx。",
            "mechanism_note": "原版 State 0x41：高速冲撞并检测命中确认。",
            "variants": [
                {"key": "light", "label": "轻 (B)", "entry_addr": 0x01992E, "anim_id": 162},
                {"key": "heavy", "label": "重 (A)", "entry_addr": 0x01994E, "anim_id": 162},
            ],
        },
        {
            "id": "chu_back", "name": "醉步切线闪避", "input": "↓↓ + A/B", "kind": "utility",
            "state_hex": "0x44",
            "desc": "灵巧切入后线纵深回避正面攻击。",
            "mechanism_note": "原版 State 0x44：执行 subi.b #8, $26 瞬切 Z 轴纵深躲避弹道。",
            "variants": [
                {"key": "base", "label": "发动", "entry_addr": 0x019980, "anim_id": 164},
            ],
        },
        {
            "id": "chu_orb", "name": "妖气炼成弹 (8级蓄力)", "input": "↓↘→ + A/B/C (可蓄力)", "kind": "projectile",
            "state_hex": "0x42→0x43", "cram_line": 1,
            "desc": "以醉拳妖气凝结释放 8 档蓄力火焰妖气弹，蓄力时周身缠绕 7 档光环！",
            "mechanism_note": "原版 State 0x42→0x43：SUB_06 蓄力球 + SUB_08 周身气环 + SUB_05 主弹 (CRAM Line 1 红金色；Lv1~3 用 HB 64..69，Lv4~7 复用 HB 4..7！)。",
            "variants": [
                {"key": "base", "label": "蓄力发射", "entry_addr": 0x0199BE, "anim_id": 166},
            ],
            "fx_hbs": [64, 65, 66, 67, 68, 69, 4, 5, 6, 7],
            "fx_preview_metas": [1, 2, 3, 4, 18, 19, 20, 21],
        },
        {
            "id": "chu_air_combo", "name": "空中醉拳连打", "input": "空中 连按 B×3 / A×3", "kind": "melee",
            "is_air": True, "state_hex": "0x02",
            "desc": "跳跃中发动多段空中醉拳压制（与幻海共享入口，自动隔离）。",
            "mechanism_note": "原版 State 0x02 空中连打，修改耗蓝自动生成角色隔离跳板。",
            "variants": [
                {"key": "light", "label": "轻 (B)", "entry_addr": 0x018AC4, "anim_id": 172},
                {"key": "heavy", "label": "重 (A)", "entry_addr": 0x018ADC, "anim_id": 173},
            ],
        },
        {
            "id": "chu_air_kick", "name": "空中醉步弹跳飞踢", "input": "空中 ↓↘→ + B / A", "kind": "melee",
            "is_air": True, "state_hex": "0x45",
            "desc": "空中斜向飞身重踢突袭，命中后自动弹跳追击。",
            "mechanism_note": "原版 State 0x45：弹跳急降飞踢。",
            "variants": [
                {"key": "light", "label": "轻 (B)", "entry_addr": 0x019A22, "anim_id": 174},
                {"key": "heavy", "label": "重 (A)", "entry_addr": 0x019A4A, "anim_id": 175},
            ],
        },
        {
            "id": "chu_super", "name": "醉步升空连环踢 (红血超杀)", "input": "↓→↗ + A (红血)", "kind": "super",
            "is_super": True, "hp_check_addr": 0x01807C, "state_hex": "0x46",
            "desc": "酎的终极狂乱升空连击超杀，末段附带超高击飞伤害。",
            "mechanism_note": "原版 State 0x46：多段上升狂乱脚击超必杀。",
            "variants": [
                {"key": "super", "label": "超杀 (A)", "entry_addr": 0x019A84, "anim_id": 170},
            ],
        },
    ],
    # 10: 户愚吕弟 (Younger Toguro)
    10: [
        {
            "id": "toguro_roar", "name": "喝声气浪 / 筋肉爆发", "input": "A+B (可连按)", "kind": "melee",
            "state_hex": "0x2D",
            "desc": "震慑全场的近身气浪多段压制技，连按按键可延长压制。",
            "mechanism_note": "原版 State 0x2D：连按延长本体气浪多段压制。",
            "variants": [
                {"key": "base", "label": "发动", "entry_addr": 0x019AEA, "anim_id": 160},
            ],
        },
        {
            "id": "toguro_flick", "name": "弹指气功弹", "input": "↓↓ + A/B", "kind": "melee",
            "state_hex": "0x03",
            "desc": "标志性超强威力指弹冲击波，单击威力毁天灭地！",
            "mechanism_note": "原版 State 0x03：动画 #161 超长距离本体冲击波判定。",
            "variants": [
                {"key": "base", "label": "发动", "entry_addr": 0x019AC0, "anim_id": 161},
            ],
        },
        {
            "id": "toguro_charge", "name": "爆冲铁山靠 / 冲刺重拳", "input": "↓↘→ + B / A", "kind": "melee",
            "state_hex": "0x47",
            "desc": "刚猛无比的高速冲锋铁肩撞击，命中确认重击击飞，可调整冲锋速度 vx。",
            "mechanism_note": "原版 State 0x47：高速冲锋命中确认铁山靠。",
            "variants": [
                {"key": "light", "label": "轻 (B)", "entry_addr": 0x019B14, "anim_id": 162},
                {"key": "heavy", "label": "重 (A)", "entry_addr": 0x019B46, "anim_id": 163},
            ],
        },
        {
            "id": "toguro_air", "name": "空中陨石急降重压", "input": "空中 ↓↓ + B / A", "kind": "melee",
            "is_air": True, "state_hex": "0x48",
            "desc": "从空中如陨石般斜向俯冲砸击对手，命中后弹跳。",
            "mechanism_note": "原版 State 0x48：高速俯冲重压 + 命中弹跳。",
            "variants": [
                {"key": "light", "label": "轻 (B)", "entry_addr": 0x019B78, "anim_id": 172},
                {"key": "heavy", "label": "重 (A)", "entry_addr": 0x019BA0, "anim_id": 173},
            ],
        },
        {
            "id": "toguro_super", "name": "100% 霸气爆发 (红血超杀)", "input": "↓→↓ + A (红血)", "kind": "super",
            "is_super": True, "hp_check_addr": 0x01840A, "state_hex": "0x49",
            "desc": "户愚吕弟 100% 形态终极毁灭超必杀！多阶段减速冲击波横扫战场。",
            "mechanism_note": "原版 State 0x49：分阶段减速推进的全场毁灭超杀。",
            "variants": [
                {"key": "super", "label": "超杀 (A)", "entry_addr": 0x019BD8, "anim_id": 170},
            ],
        },
    ],
}


def _scan_68k_entry_block(rom: bytes, entry_addr: int) -> dict[str, Any]:
    """Pure-Python 68000 opcode verifier/scanner for Treasure's 0x018946..0x019C1C move entries.
    Follows up to 2 short/word branches (`bra.b`/`bra.w`) to also catch shared tail `vx` writes
    (e.g., Genkai's 0x1898E -> bra 0x189CC setting `$10(a5) = 0x40000`).
    """
    out: dict[str, Any] = {
        "entry_addr": entry_addr,
        "sp_addr": None, "default_sp": None,
        "vx_addr": None, "default_vx": None, "vx_shared_tail": False,
        "vy_addr": None, "default_vy": None,
        "shared_entry": entry_addr in SHARED_NATIVE_ENTRIES,
    }
    cur = entry_addr
    visited: set[int] = set()
    for hop in range(3):
        if cur in visited or cur < 0x18900 or cur >= 0x19C1C:
            break
        visited.add(cur)
        p = cur
        limit = min(cur + 0x70, 0x19C1C)
        jumped = False
        while p + 2 <= limit:
            w = struct.unpack_from(">H", rom, p)[0]
            # move.w #imm16, d0 -> 30 3C [u16]
            if w == 0x303C and p + 4 <= limit:
                if out["sp_addr"] is None:
                    out["sp_addr"] = p
                    out["default_sp"] = struct.unpack_from(">H", rom, p + 2)[0]
                p += 4
                continue
            # move.l #imm32, disp(a5) -> 2B 7C [i32] [u16 disp]
            if w == 0x2B7C and p + 8 <= limit:
                val, disp = struct.unpack_from(">iH", rom, p + 2)
                if disp == 0x0010 and out["vx_addr"] is None:
                    out["vx_addr"] = p
                    out["default_vx"] = round(val / 65536.0, 4)
                    out["vx_shared_tail"] = (hop > 0)
                elif disp == 0x0014 and out["vy_addr"] is None:
                    out["vy_addr"] = p
                    out["default_vy"] = round(val / 65536.0, 4)
                p += 8
                continue
            # move.b #imm8, disp(a5) -> 1B 7C 00 xx [u16 disp] (6 bytes)
            if w == 0x1B7C and p + 6 <= limit:
                p += 6
                continue
            # move.w #imm16, disp(a5) -> 3B 7C [u16] [u16 disp] (6 bytes)
            if w == 0x3B7C and p + 6 <= limit:
                p += 6
                continue
            # bsr.w / beq.w / bne.w / bra.w (4 bytes)
            if w in (0x6100, 0x6700, 0x6600) and p + 4 <= limit:
                p += 4
                continue
            if w == 0x6000 and p + 4 <= limit:
                disp = struct.unpack_from(">h", rom, p + 2)[0]
                tgt = p + 2 + disp
                if tgt in (0x19C1C, 0x19C44):
                    return out
                cur = tgt
                jumped = True
                break
            # bra.b (2 bytes, 0x60xx where xx != 0)
            if (w & 0xFF00) == 0x6000 and (w & 0xFF) != 0:
                disp = struct.unpack(">b", bytes([w & 0xFF]))[0]
                tgt = p + 2 + disp
                if tgt in (0x19C1C, 0x19C44):
                    return out
                cur = tgt
                jumped = True
                break
            # rts
            if w == 0x4E75:
                return out
            # Other common 4-byte / 6-byte instructions in entry blocks
            if w in (0x0C00, 0x422D, 0x426D):  # cmpi.b #imm, d0 / clr.b d(a5) / clr.w d(a5)
                p += 4
                continue
            if w == 0x082D:  # btst.b #imm, d(a5) (6 bytes)
                p += 6
                continue
            p += 2
        if not jumped:
            break
    return out


def decode_rom_fx_hitbox_info(rom: bytes, hb_id: int) -> dict[str, Any] | None:
    """Read one real 1994 ROM projectile FX hitbox entry from 0x000D9A3A."""
    if hb_id < 0 or hb_id >= ROM_FX_HBOX_COUNT:
        return None
    w0, off = struct.unpack_from(">HH", rom, ROM_FX_HBOX_ADDR + hb_id * 4)
    flags = (w0 >> 8) & 0xFF
    meta_slot = w0 & 0xFF
    if not (flags & 0x40):
        return None
    data_addr = ROM_FX_HBOX_ADDR + off
    dmg, chip, prop, hflag = struct.unpack_from(">BBBB", rom, data_addr)
    return {
        "hb_id": hb_id,
        "label": FX_HB_LABELS.get(hb_id, f"特效判定 #{hb_id}"),
        "meta_slot": meta_slot,
        "flags": flags,
        "rom_addr": data_addr,
        "default_damage": int(dmg),
        "default_chip": int(chip),
        "prop": int(prop),
        "flag": int(hflag),
    }


def _infer_native_override_cmd(input_str: str, is_air: bool = False) -> tuple[str | None, str | None]:
    """Infer matching Skill-Forge (cmd_motion, cmd_button) to cleanly intercept a native move in Hybrid mode."""
    s = (input_str or "").replace(" ", "")
    mot: str | None = None
    for tok, cid in (
        ("↓↘→↓↘→", "236236"),
        ("↓→↓→", "2626"),
        ("→↓→↓", "6262"),
        ("↓↓→", "226"),
        ("→↓→", "626"),
        ("↓→↓", "262"),
        ("↓→↗", "269"),
        ("↓↘→", "236"),
        ("↓↓", "22"),
        ("↓↑", "28"),
        ("↑↑", "88"),
        ("A+B", "ab"),
        ("连按", "mash"),
    ):
        if tok in s:
            mot = cid
            break
    if mot is None:
        return None, None
    # Air slot only supports air-allowed motions
    if is_air and mot not in ("236", "22", "33", "626", "262", "ab", "214", "46", "64", "426", "624"):
        return None, None
    if mot == "ab":
        return mot, "A/B"
    if any(t in s for t in ("A/B/C", "C/B/A", "B/A/C")):
        btn = "A/B/C"
    elif any(t in s for t in ("A/B", "B/A", "B×3/A×3")):
        btn = "A/B"
    elif "+A" in s:
        btn = "A"
    elif "+B" in s:
        btn = "B"
    elif "+C" in s:
        btn = "C"
    else:
        btn = "A/B"
    return mot, btn


def decode_native_moves_for_fighter(
    rom: bytes,
    slot: int,
    animations: dict[str, list[dict[str, Any]]],
    hitboxes: list[dict[str, Any]],
    overrides: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Decode ALL real native special moves for fighter `slot` (0..10) straight from the official ROM,
    merged with any user `native_move_overrides` from `character.json`."""
    sl = int(slot)
    specs = NATIVE_MOVE_SPECS.get(sl, [])
    ov_root = overrides or {}
    ov_moves = ov_root.get("moves") or {}
    ov_fx_hbs = ov_root.get("fx_hitboxes") or {}

    result: list[dict[str, Any]] = []
    for sp in specs:
        mid = sp["id"]
        mv_ov = ov_moves.get(mid) or {}

        # Red-HP threshold if super move
        hp_addr = sp.get("hp_check_addr")
        default_hp = None
        cur_hp = None
        if hp_addr is not None:
            op, hp_val, disp = struct.unpack_from(">HHH", rom, hp_addr)
            if op == 0x0C6D and disp == 0x0078:
                default_hp = int(hp_val)
                cur_hp = int(mv_ov.get("hp_threshold", default_hp))

        # Variants (light/heavy/near/mid/far)
        variants_out: list[dict[str, Any]] = []
        ov_vars = mv_ov.get("variants") or {}
        for v in sp.get("variants", []):
            vkey = v["key"]
            scanned = _scan_68k_entry_block(rom, int(v["entry_addr"]))
            vov = ov_vars.get(vkey) or {}
            aid = int(v["anim_id"])
            kfs = animations.get(str(aid), [])
            total_f = 0
            startup_f = None
            active_f = 0
            last_act_end = 0
            hit_dmgs: list[int] = []
            seen_hb_order: list[int] = []
            for kf in kfs:
                dur = int(kf.get("dur", 0))
                if dur == 255:
                    dur = 8  # hold-to-charge display placeholder
                hi = int(kf.get("hb_slot", 0))
                is_atk = False
                if 0 <= hi < len(hitboxes):
                    ah = hitboxes[hi].get("attack_hdr")
                    if ah and int(ah.get("damage", 0)) > 0:
                        is_atk = True
                        hit_dmgs.append(int(ah["damage"]))
                        if hi not in seen_hb_order:
                            seen_hb_order.append(hi)
                if is_atk:
                    if startup_f is None:
                        startup_f = total_f + 1
                    active_f += dur
                    last_act_end = total_f + dur
                total_f += dur
            fd = {
                "total": total_f,
                "startup": startup_f,
                "active": active_f,
                "recovery": max(0, total_f - last_act_end) if startup_f is not None else 0,
            }

            def_sp = scanned["default_sp"]
            def_vx = scanned["default_vx"]
            def_vy = scanned["default_vy"]
            variants_out.append({
                "key": vkey,
                "label": v["label"],
                "entry_addr": f"0x{int(v['entry_addr']):06X}",
                "anim_id": aid,
                "shared_entry": scanned["shared_entry"],
                "sp_addr": scanned["sp_addr"],
                "default_sp": def_sp,
                "sp_cost": int(vov["sp_cost"]) if "sp_cost" in vov and vov["sp_cost"] is not None else def_sp,
                "vx_addr": scanned["vx_addr"],
                "vx_shared_tail": scanned["vx_shared_tail"],
                "default_vx": def_vx,
                "vx": round(float(vov["vx"]), 4) if "vx" in vov and vov["vx"] is not None else def_vx,
                "vy_addr": scanned["vy_addr"],
                "default_vy": def_vy,
                "vy": round(float(vov["vy"]), 4) if "vy" in vov and vov["vy"] is not None else def_vy,
                "total_frames": fd["total"],
                "startup": fd["startup"],
                "active": fd["active"],
                "recovery": fd["recovery"],
                "melee_hits": len(hit_dmgs),
                "melee_damages": hit_dmgs,
                "melee_total_dmg": sum(hit_dmgs),
                "melee_hb_slots": seen_hb_order,
            })

        # Native ROM projectile FX hitboxes
        fx_hbs_out: list[dict[str, Any]] = []
        for hb_id in sp.get("fx_hbs", []):
            finfo = decode_rom_fx_hitbox_info(rom, int(hb_id))
            if finfo is not None:
                fov = ov_fx_hbs.get(str(hb_id)) or {}
                finfo["damage"] = int(fov.get("damage", finfo["default_damage"]))
                finfo["chip"] = int(fov.get("chip", finfo["default_chip"]))
                fx_hbs_out.append(finfo)

        ov_mot, ov_btn = _infer_native_override_cmd(sp.get("input", ""), bool(sp.get("is_air", False)))
        result.append({
            "id": mid,
            "name": sp["name"],
            "input": sp["input"],
            "override_motion": ov_mot,
            "override_button": ov_btn,
            "kind": sp.get("kind", "melee"),
            "state_hex": sp.get("state_hex", ""),
            "cram_line": int(sp.get("cram_line", 0)),
            "is_air": bool(sp.get("is_air", False)),
            "is_super": bool(sp.get("is_super", False)),
            "desc": sp.get("desc", ""),
            "mechanism_note": sp.get("mechanism_note", ""),
            "primary_anim_id": int(sp["variants"][0]["anim_id"]) if sp.get("variants") else 160,
            "hp_check_addr": hp_addr,
            "default_hp_threshold": default_hp,
            "hp_threshold": cur_hp,
            "variants": variants_out,
            "fx_hitboxes": fx_hbs_out,
            "fx_preview_metas": list(sp.get("fx_preview_metas", [])),
        })
    return result


def get_battle_fx_cram_palette(
    rom: bytes,
    cram_line: int | None,
    fighter_pal: list[list[int]],
) -> list[list[int]]:
    """Composite authentic 1994 Battle VDP CRAM palette line strictly in RAM (zero assets saved).

    In Treasure's 1994 battle engine (0x011F9E & 0x00FC6C):
      - Indices [0..5] come from the shared battle CRAM table @ ROM 0x0027FF68 + cram_line * 32
        (Line 1 = Red/Gold Fire, Line 2 = Blue/Cyan Spirit & Black Dragon, Line 3 = Emerald Plant/Shadow).
      - Indices [6..15] come from the fighter's palette.
    """
    pal = [list(c) for c in fighter_pal[:16]]
    while len(pal) < 16:
        pal.append([0, 0, 0])
    if cram_line in (1, 2, 3) and len(rom) >= ROM_BATTLE_CRAM_ADDR + 128:
        base = ROM_BATTLE_CRAM_ADDR + int(cram_line) * 32
        cram_rgb = decode_cram_palette(rom[base : base + 32])
        for i in range(6):
            pal[i] = [int(cram_rgb[i][0]), int(cram_rgb[i][1]), int(cram_rgb[i][2])]
    return pal


def list_fighter_native_fx_metas(slot: int, rom: bytes | None = None) -> list[dict[str, Any]]:
    """Return deduplicated list of real 1994 ROM FX items (exact FX_HB -> meta_slot + body/deco metas)
    used by fighter `slot`, tagged with their authentic 1994 Battle VDP CRAM Line (1/2/3)."""
    seen_hbs: set[int] = set()
    seen_deco: set[tuple[int, int]] = set()
    out: list[dict[str, Any]] = []
    for sp in NATIVE_MOVE_SPECS.get(int(slot), []):
        cram_line = int(sp.get("cram_line", 0))
        hbs = [int(x) for x in sp.get("fx_hbs", [])]
        metas = [int(x) for x in sp.get("fx_preview_metas", [])]
        covered_metas: set[int] = set()

        # 1. Exact FX_HB entries (using real ROM meta_slot from 0x000D9A3A when rom is supplied!)
        for idx, hb_id in enumerate(hbs):
            if hb_id in seen_hbs:
                continue
            seen_hbs.add(hb_id)
            m_slot = None
            if rom is not None:
                finfo = decode_rom_fx_hitbox_info(rom, hb_id)
                if finfo is not None:
                    m_slot = int(finfo["meta_slot"])
            if m_slot is None:
                m_slot = metas[idx] if idx < len(metas) else (metas[0] if metas else hb_id)
            covered_metas.add(m_slot)
            out.append({
                "meta_slot": int(m_slot),
                "hb_id": int(hb_id),
                "cram_line": cram_line,
                "move_id": sp["id"],
                "move_name": sp["name"],
                "label": FX_HB_LABELS.get(hb_id, f"{sp['name']} #{idx + 1}"),
            })

        # 2. Extra decorative/body meta-sprites (e.g. Hiei Black Dragon body coils 43..45 & flame aura 46)
        for m in metas:
            if m in covered_metas:
                continue
            key = (int(m), cram_line)
            if key in seen_deco:
                continue
            seen_deco.add(key)
            out.append({
                "meta_slot": int(m),
                "hb_id": None,
                "cram_line": cram_line,
                "move_id": sp["id"],
                "move_name": sp["name"],
                "label": FX_DECO_META_LABELS.get(int(m), f"{sp['name']} · 帧#{m}"),
            })
    return out


def render_rom_fx_meta_png(
    rom: bytes,
    meta_slot: int,
    palette: list[list[int]],
    *,
    crop: bool = True,
    cram_line: int | None = None,
) -> bytes:
    """Decode one real 1994 ROM FX meta-sprite (0x000D8F1A + 0x00240000) strictly in RAM
    using its authentic 1994 Battle VDP CRAM Line (0x0027FF68) and render to transparent PNG bytes
    (NEVER saved to disk)."""
    from .vanilla_decoder import decode_meta_sprite_slot

    eff_pal = get_battle_fx_cram_palette(rom, cram_line, palette)
    arr = decode_meta_sprite_slot(rom, ROM_FX_BANK_ADDR, ROM_FX_META_ADDR, ROM_FX_META_END, int(meta_slot), y_offset_rom=0)
    if crop and np.any(arr > 0):
        ys, xs = np.where(arr > 0)
        y0 = max(0, int(ys.min()) - 2)
        y1 = min(CANVAS_H, int(ys.max()) + 3)
        x0 = max(0, int(xs.min()) - 2)
        x1 = min(CANVAS_W, int(xs.max()) + 3)
        # Keep square-ish aspect for neat thumbnail display
        h = y1 - y0
        w = x1 - x0
        side = max(h, w, 24)
        cy = (y0 + y1) // 2
        cx = (x0 + x1) // 2
        ny0 = max(0, cy - side // 2)
        nx0 = max(0, cx - side // 2)
        ny1 = min(CANVAS_H, ny0 + side)
        nx1 = min(CANVAS_W, nx0 + side)
        arr = arr[ny0:ny1, nx0:nx1]
    img = indexed_to_rgba(arr, eff_pal)
    buf = io.BytesIO()
    if isinstance(img, Image.Image):
        img.save(buf, format="PNG")
    else:
        Image.fromarray(img, mode="RGBA").save(buf, format="PNG")
    return buf.getvalue()


def compile_native_move_patches(
    orig_rom: bytes,
    slot: int,
    native_move_overrides: dict[str, Any] | None,
    *,
    trampoline_base: int,
) -> tuple[list[tuple[int, bytes]], int, dict[str, Any]]:
    """Compile pure JSON `native_move_overrides` into exact 68000 in-RAM patch chunks.

    Returns `(chunks, bytes_used_at_trampoline_base, stats)`.
    - Exclusive entries (`sp_cost`, `hp_threshold`, `vx`, `vy`) patch the verified ROM immediate directly.
    - Shared entries (`0x18AC4`, `0x18ADC`, `0x18EA8`, `0x18EC0`) emit a per-fighter `$08(a5) == char_id`
      28-byte trampoline at `trampoline_base` so modifying Genkai/Yusuke NEVER affects Chu!
    - Native projectile FX hitbox overrides patch `[u8 damage, u8 chip]` at `0x000D9A3A + off`.
    """
    if not native_move_overrides:
        return [], 0, {"sp_patches": 0, "hp_patches": 0, "vel_patches": 0, "fx_dmg_patches": 0, "shared_trampolines": 0}

    sl = int(slot)
    char_id = int(ROM_FIGHTER_SLOTS[sl]["char_id"])
    specs = NATIVE_MOVE_SPECS.get(sl, [])
    ov_moves = native_move_overrides.get("moves") or {}
    ov_fx_hbs = native_move_overrides.get("fx_hitboxes") or {}

    chunks: list[tuple[int, bytes]] = []
    tramp_cursor = trampoline_base
    patched_addrs: set[int] = set()
    stats = {"sp_patches": 0, "hp_patches": 0, "vel_patches": 0, "fx_dmg_patches": 0, "shared_trampolines": 0}

    for sp in specs:
        mid = sp["id"]
        mv_ov = ov_moves.get(mid)
        if not isinstance(mv_ov, dict):
            continue

        # 1. Red-HP super threshold override
        hp_addr = sp.get("hp_check_addr")
        if hp_addr is not None and "hp_threshold" in mv_ov and mv_ov["hp_threshold"] is not None:
            op, orig_hp, disp = struct.unpack_from(">HHH", orig_rom, hp_addr)
            if op == 0x0C6D and disp == 0x0078:
                new_hp = max(1, min(223, int(mv_ov["hp_threshold"])))
                if new_hp != orig_hp:
                    chunks.append((hp_addr + 2, struct.pack(">H", new_hp)))
                    stats["hp_patches"] += 1

        # 2. Per-variant SP / vx / vy overrides
        ov_vars = mv_ov.get("variants") or {}
        for v in sp.get("variants", []):
            vkey = v["key"]
            vov = ov_vars.get(vkey)
            if not isinstance(vov, dict):
                continue
            scanned = _scan_68k_entry_block(orig_rom, int(v["entry_addr"]))

            # SP cost
            sp_addr = scanned["sp_addr"]
            if sp_addr is not None and "sp_cost" in vov and vov["sp_cost"] is not None:
                op, orig_sp = struct.unpack_from(">HH", orig_rom, sp_addr)
                new_sp = max(0, min(223, int(vov["sp_cost"])))
                if op == 0x303C and new_sp != orig_sp and sp_addr not in patched_addrs:
                    patched_addrs.add(sp_addr)
                    if scanned["shared_entry"]:
                        # Verify next 4 bytes are `bsr.w $19c46` (61 00 disp)
                        bsr_op, bsr_disp = struct.unpack_from(">Hh", orig_rom, sp_addr + 4)
                        if bsr_op == 0x6100 and (sp_addr + 6 + bsr_disp) == 0x019C46:
                            if new_sp == 0:
                                # 0-SP free cast: return d0=1 without calling $19C46 (since $19C46 leaves d0=0 -> treated as fail!)
                                stub = (
                                    struct.pack(">HHH", 0x0C6D, char_id, 0x0020)
                                    + b"\x66\x04"  # skip moveq #1,d0 (2B) + rts (2B)
                                    + b"\x70\x01\x4E\x75"
                                    + struct.pack(">HH", 0x303C, orig_sp)
                                    + b"\x4E\xF9" + struct.pack(">I", 0x00019C46)
                                )
                            else:
                                # Emit 28-byte isolated trampoline @ tramp_cursor:
                                #   cmpi.w #char_id, $20(a5)   ; 0C 6D [u16 char_id] 00 20 (6B)
                                #   bne.s  +10                 ; 66 0A                     (2B)
                                #   move.w #new_sp, d0         ; 30 3C [u16 new_sp]        (4B)
                                #   jmp    $00019C46           ; 4E F9 00 01 9C 46         (6B)
                                #   move.w #orig_sp, d0        ; 30 3C [u16 orig_sp]       (4B)
                                #   jmp    $00019C46           ; 4E F9 00 01 9C 46         (6B)
                                stub = (
                                    struct.pack(">HHH", 0x0C6D, char_id, 0x0020)
                                    + b"\x66\x0A"  # skip 4B move.w + 6B jmp = 10 bytes!
                                    + struct.pack(">HH", 0x303C, new_sp)
                                    + b"\x4E\xF9" + struct.pack(">I", 0x00019C46)
                                    + struct.pack(">HH", 0x303C, orig_sp)
                                    + b"\x4E\xF9" + struct.pack(">I", 0x00019C46)
                                )
                            chunks.append((tramp_cursor, stub))
                            # Replace 8 bytes (`move.w #orig_sp, d0; bsr.w $19C46`) with `jsr tramp(abs.l); nop`
                            chunks.append((sp_addr, b"\x4E\xB9" + struct.pack(">I", tramp_cursor) + b"\x4E\x71"))
                            tramp_cursor += len(stub)
                            stats["shared_trampolines"] += 1
                            stats["sp_patches"] += 1
                    elif new_sp == 0:
                        # $19C46 returns d0=sp_cost as success flag (d0==0 aborts move!), so for 0-SP free cast
                        # replace the 8-byte `move.w #orig_sp, d0; bsr.w $19C46` with `moveq #1, d0; nop; nop; nop`!
                        bsr_op, bsr_disp = struct.unpack_from(">Hh", orig_rom, sp_addr + 4)
                        if bsr_op == 0x6100 and (sp_addr + 6 + bsr_disp) == 0x019C46:
                            chunks.append((sp_addr, b"\x70\x01\x4E\x71\x4E\x71\x4E\x71"))
                            stats["sp_patches"] += 1
                    else:
                        chunks.append((sp_addr + 2, struct.pack(">H", new_sp)))
                        stats["sp_patches"] += 1

            # Horizontal velocity vx ($10(a5))
            vx_addr = scanned["vx_addr"]
            if vx_addr is not None and "vx" in vov and vov["vx"] is not None:
                op, orig_raw, disp = struct.unpack_from(">HiH", orig_rom, vx_addr)
                if op == 0x2B7C and disp == 0x0010 and vx_addr not in patched_addrs:
                    new_raw = int(round(max(-16.0, min(16.0, float(vov["vx"]))) * 65536.0))
                    if new_raw != orig_raw:
                        patched_addrs.add(vx_addr)
                        chunks.append((vx_addr + 2, struct.pack(">i", new_raw)))
                        stats["vel_patches"] += 1

            # Vertical velocity vy ($14(a5))
            vy_addr = scanned["vy_addr"]
            if vy_addr is not None and "vy" in vov and vov["vy"] is not None:
                op, orig_raw, disp = struct.unpack_from(">HiH", orig_rom, vy_addr)
                if op == 0x2B7C and disp == 0x0014 and vy_addr not in patched_addrs:
                    new_raw = int(round(max(-16.0, min(16.0, float(vov["vy"]))) * 65536.0))
                    if new_raw != orig_raw:
                        patched_addrs.add(vy_addr)
                        chunks.append((vy_addr + 2, struct.pack(">i", new_raw)))
                        stats["vel_patches"] += 1

    # 3. Native projectile FX hitbox damage/chip overrides (strictly whitelisted to this fighter's FX HBs!)
    allowed_fx_hbs: set[int] = set()
    for sp in specs:
        allowed_fx_hbs.update(int(x) for x in sp.get("fx_hbs", []))
    for k, fov in ov_fx_hbs.items():
        try:
            hb_id = int(k)
        except (TypeError, ValueError):
            continue
        if hb_id not in allowed_fx_hbs or not isinstance(fov, dict):
            continue
        finfo = decode_rom_fx_hitbox_info(orig_rom, hb_id)
        if finfo is None:
            continue
        new_dmg = max(0, min(223, int(fov.get("damage", finfo["default_damage"]))))
        new_chip = max(0, min(127, int(fov.get("chip", finfo["default_chip"]))))
        if new_dmg != finfo["default_damage"] or new_chip != finfo["default_chip"]:
            chunks.append((finfo["rom_addr"], struct.pack(">BB", new_dmg, new_chip)))
            stats["fx_dmg_patches"] += 1

    return chunks, (tramp_cursor - trampoline_base), stats
