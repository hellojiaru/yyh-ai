# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Programmable 68000 Skill-Forge Primitive Compiler & Preset Library (v1.8).

Architecture (Zero-Copyright, Pure-Logic 68000 Compiler):
  - Separates visual data editing (Web IDE) from hardcore 1994 combat mechanics (API + Agent Skill).
  - Any of the 7 modular skill slots (in Original Characters OR Vanilla Hybrid/Replace Mods) can set
    `behavior = "custom_script"` with a pure-JSON declarative `script` payload stored in `character.json`
    and exported cleanly inside `.yyhchar` (ZERO ROM bytes, ZERO copyrighted sprites!).
  - Compiles directly into native Motorola 68000 machine code inside the fighter's isolated 12KB
    `arena["engine"]`, sharing verified Treasure 1994 RAM conventions from
    `docs/ROM_SKILLS_AND_MECHANICS_ATLAS.md`.

Fighter Scratch Bytes Used Safely During State 0x21 / 0x22 (`a5`):
  - `$4C(a5)` : Custom skill slot tag (`0x80 | slot_idx` in Hybrid mode, `slot_idx` in Original/Replace)
  - `$4D(a5)` : 8-bit Skill-Forge scratch flags (`once_flag` / `set_flag` / `on_flag`, auto-cleared on enter)
  - `$4E(a5)` : Round-robin sub-object slot cursor (`0..2 -> +$100 / +$200 / +$300`, auto-cleared on enter)
  - `$4F(a5)` : Elapsed frame counter inside the current cast (`0..255`, auto-cleared on enter)
"""
from __future__ import annotations

import copy
from typing import Any

from .fx_builder import (
    FX_ANIM_CLONE_CAST,
    FX_ANIM_IMPACT_BURST,
    FX_ANIM_OVERCHARGE_LV9,
    FX_ANIM_OVERCHARGE_LV10,
    FX_ANIM_OVERCHARGE_LV11,
    FX_ANIM_SKILL_BASE,
    FX_ANIM_SIGIL,
    FX_ANIM_SUPER_FINISH,
    FX_ANIM_SUPER_VISUAL,
    FX_ANIM_SUPER_IMPACT_VISUAL,
    FX_ANIM_BODY_BOMBS_VISUAL,
    BODY_BOMB_ORBIT_META, BODY_BOMB_ORBIT_STEPS, BODY_BOMB_ORBIT_VRAM,
    BODY_BOMB_SPIKED_STEPS, BODY_BOMB_SPIKED_TILES, BODY_BOMB_BLAST_TICKS,
    FX_SPEC_BY_KEY,
)

SKILL_FORGE_VERSION = 1

# Verified 1994 Official ROM Global FX Tables (read by ROM at runtime; ZERO bytes copied into .yyhchar!)
ROM_NATIVE_FX_META = 0x000D8F1A
ROM_NATIVE_FX_BANK = 0x00240000
ROM_NATIVE_FX_ANIM = 0x000D92CA
ROM_NATIVE_FX_HBOX = 0x000D9A3A

# Verified Treasure 1994 Particle / Flash Subroutines
FN_FX_HIT_SPARK   = 0x0001FDBE  # d5.w=x, d6.w=y (allocates from global pool!)
FN_FX_DRAGON_BLAST = 0x0001FDFA # d5.w=x, d6.w=y (Black Dragon explosion!)
FN_DYN_POOL_ALLOC = 0x0001FAB4  # d0.l=handler -> allocates 0x80-byte slot in $FF9400..$FF9BFF -> a0 (or 0)
ROM_SIN_TABLE     = 0x00034000  # 1024 signed 16-bit sine entries (peak +-16384)
ROM_COS_TABLE     = 0x00034200  # 1024 signed 16-bit cosine entries (peak +-16384)
ROM_SUB11_DRAGON  = 0x00013BB6  # Hiei native controllable Black Dragon head
ROM_SUB12_AURA    = 0x00013FC8  # Hiei native Absorbed Black Dragon Phase-2 aura
HIEI_NORMAL_TBL90 = 0x00012578  # Hiei native normal physics table (restored after Phase 2)
HIEI_PHASE2_TBL90 = 0x00015946  # Hiei Phase-2 enhanced physics table
DRAGON_MAGIC_TAG  = 0x44524147  # "DRAG" tag in $68(a0) of dynamic-pool homing Black Dragons
BODY_BOMBS_BONUS  = 0xFC       # Main fighter only. Cleared by the round-initialization hook.
BODY_BOMB_IMPACT_Y = 0xF6
BODY_BOMB_PHASE = 0xF8
BODY_BOMB_FLASH = 0xF9
BODY_BOMB_IMPACT_X = 0xFA
BODY_BOMB_COUNT = 0xFC
BODY_BOMB_DAMAGE = 0xFD
BODY_BOMB_LAUNCH_BIT = 7        # Damage byte flag; the flash byte uses the same bit while a hit is resolving.
BODY_BOMB_BLAST_SFX = 0x79      # The engine's shared projectile explosion cue.
FN_QUEUE_BATTLE_SFX = 0x00021960
FN_HIT_BLOWBACK = 0x0001F660     # Native airborne blowback state and reaction animation, A4 = victim.
FN_FX_MEGA_BLAST  = 0x0001FE36  # d5.w=x, d6.w=y (massive Lv7/Lv8 Spirit Gun explosion!)
FN_FIGHTER_KO_SFX = 0x0001FA70  # a4=defeated fighter (KO scream + $F558=0xA0 slow-mo!)
FN_FX_DASH_DUST   = 0x00020202  # a5=fighter
FN_FX_GROUND_DUST = 0x00020250  # a5=fighter
FN_FX_BLACK_FLAME = 0x0002029E  # a5=fighter
FN_FIGHTER_EXIT   = 0x00015AFC
FN_TO_NEUTRAL     = 0x00018440
FN_FX_ANIM_TICK   = 0x00019C96
FN_DRAW_SPRITE    = 0x0001EB40
FN_CHECK_COLLIDE  = 0x000156F0
FN_OBJ_RENDER_RET = 0x00001580
FN_OBJ_DESTROY    = 0x00003556

# Curated ROM Native FX Animation IDs (0x000D92CA) for `spawn_projectile(fx_source="rom_native")`
ROM_NATIVE_FX_CATALOG: list[dict[str, Any]] = [
    {"id": 0,  "name": "灵丸 Lv1",         "cram_line": 2, "dmg": 6},
    {"id": 1,  "name": "灵丸 Lv2",         "cram_line": 2, "dmg": 8},
    {"id": 2,  "name": "灵丸 Lv3",         "cram_line": 2, "dmg": 12},
    {"id": 3,  "name": "灵丸 Lv4",         "cram_line": 2, "dmg": 16},
    {"id": 4,  "name": "灵丸 Lv5",         "cram_line": 2, "dmg": 24},
    {"id": 5,  "name": "灵丸 Lv6",         "cram_line": 2, "dmg": 32},
    {"id": 6,  "name": "灵丸 Lv7",         "cram_line": 2, "dmg": 48},
    {"id": 7,  "name": "灵丸 Lv8 (满蓄力)", "cram_line": 2, "dmg": 64},
    {"id": 8,  "name": "幻海灵光弹弹珠",    "cram_line": 2, "dmg": 6},
    {"id": 10, "name": "藏马蔷薇投掷",      "cram_line": 1, "dmg": 4},
    {"id": 11, "name": "藏马蔷薇花瓣",      "cram_line": 1, "dmg": 8},
    {"id": 12, "name": "桑原次元地裂斩",    "cram_line": 2, "dmg": 8},
    {"id": 13, "name": "桑原灵力手里剑",    "cram_line": 1, "dmg": 8},
    {"id": 16, "name": "黑龙波龙头(直行)",  "cram_line": 2, "dmg": 88},
    {"id": 20, "name": "仙水裂蹴红球波(轻)", "cram_line": 1, "dmg": 12},
    {"id": 21, "name": "仙水裂蹴红球波(中)", "cram_line": 1, "dmg": 12},
    {"id": 22, "name": "仙水裂蹴红球波(重)", "cram_line": 1, "dmg": 12},
    {"id": 25, "name": "仙水圣光气弹",      "cram_line": 1, "dmg": 64},
    {"id": 33, "name": "酎妖气炼成弹 Lv1",  "cram_line": 1, "dmg": 8},
    {"id": 34, "name": "酎妖气炼成弹 Lv2",  "cram_line": 1, "dmg": 12},
    {"id": 35, "name": "酎妖气炼成弹 Lv3",  "cram_line": 1, "dmg": 16},
]

# Self-describing catalog exposed via REST `/api/v1/skill-forge/catalog` & `/api/v1/meta`
SKILL_FORGE_CONDITIONS: list[dict[str, Any]] = [
    {"type": "always",          "params": [],                                 "desc": "状态内每一帧都执行"},
    {"type": "on_enter",        "params": [],                                 "desc": "出招首帧 (kf==0 && tick==0)"},
    {"type": "at_kf",           "params": ["kf", "tick?"],                    "desc": "指定动画关键帧与帧内计数触发"},
    {"type": "kf_range",        "params": ["min_kf", "max_kf", "every_n?"],   "desc": "在关键帧区间 [min_kf..max_kf] 内持续触发"},
    {"type": "on_hit_confirm",  "params": [],                                 "desc": "近身/突进攻击命中对手 ($89 bit 0)"},
    {"type": "on_clean_hit",    "params": ["kf", "include_launch"],           "desc": "该关键帧的本体命中已清除目标掩码且目标进入受创动作，排除格挡"},
    {"type": "on_guard_or_hit", "params": [],                                 "desc": "攻击命中或被对手防御 ($89 bit 0/3)"},
    {"type": "on_got_hit",      "params": [],                                 "desc": "架势期间受到敌方攻击 ($89 bit 2，当身核心)"},
    {"type": "on_button_press", "params": ["buttons"],                        "desc": "出招中按下按键 (A/B/C/A_OR_B/ANY，$72 边沿)"},
    {"type": "on_dir_held",     "params": ["dir"],                            "desc": "出招中按住方向 (U/D/L/R/F/B，$71 按住，F/B 自动随朝向翻转)"},
    {"type": "on_flag",         "params": ["flag", "value?"],                 "desc": "检测 $4D(a5) 内部状态标志位 (0..7) 是否为 1/0"},
]

SKILL_FORGE_PRIMITIVES: list[dict[str, Any]] = [
    {
        "op": "reflect_projectiles",
        "title": "🪞 飞行道具反冲 (灵光镜核心)",
        "desc": "扫描全屏 12 个子对象槽位，将进入反冲窗口的敌方移动飞行道具原地改写归属 ($6E/$70)、翻转朝向 ($61)、取反并加速速度 ($10/$14)、重置命中掩码 ($94=0xFFFFFFFF) 反弹回去！",
        "params": ["front_range", "back_range", "range_y", "speed_boost", "negate_vy", "sp_gain", "flash", "set_flag"],
    },
    {
        "op": "spawn_projectile",
        "title": "⚡ 自定义 / 原版飞行道具 & 可控召唤体 / 可踢雷桩",
        "desc": "发射自定义 16 色特效弹、1994 原版 ROM 特效弹、十字键实时制导召唤体（垂直弯道/4向自由操控 + 多段命中 + 撞回自身吸收觉醒）或可斩踢/可引爆浮空道具！",
        "params": [
            "dx", "dy", "vx", "vy", "slot", "fx_source", "rom_fx_anim", "cram_line",
            "gravity", "homing_y", "pierce", "die_on_anim_end", "arm_frames",
            "burst_on_hit", "burst_on_ground", "finisher",
            "steer_mode", "steer_accel", "max_speed", "multi_hit_interval",
            "lifetime", "trail_spark", "self_absorb", "kickable", "kick_vx",
        ],
    },
    {
        "op": "detonate_stakes",
        "title": "🌩️ 场上设置物连锁引爆 (雷桩 / 陷阱联动)",
        "desc": "扫描本角色 3 个子对象槽位中存活的可踢/设置物（kickable=True），将其同时转化为天雷落柱、爆裂波或追踪弹并触发震屏爆响，可选写入 set_flag 供空场回退逻辑判断！",
        "params": ["fx_mode", "launch_vx", "homing_y", "sound", "shake_frames", "shake_amp", "set_flag"],
    },
    {
        "op": "spawn_fx_burst",
        "title": "✨ 瞬态特效 / 原版粒子爆发",
        "desc": "瞬态特效贴图、无判定技能精灵或原版粒子。爆破类特效可用 sound=explosion 同步播放原生爆响。",
        "params": ["kind", "dx", "dy", "slot", "sound", "sound_delay"],
    },
    {
        "op": "camera_shake",
        "title": "镜头震动",
        "desc": "短时设置战斗镜头震动，保留正在播放的更长震动",
        "params": ["frames", "amplitude"],
    },
    {
        "op": "time_stop_enemies",
        "title": "⏱️ 全屏敌方时停冻结 (树超杀机制)",
        "desc": "向场上全部敌方角色写入 $69 冻帧计时器 (1..255 帧)",
        "params": ["frames"],
    },
    {
        "op": "counter_strike",
        "title": "⚔️ 当身受击免疫与反制 (仙水机制)",
        "desc": "清除受击标志 $89、返还血量并可选冻结攻击者，常与 on_got_hit + teleport/jump_kf 组合",
        "params": ["refund_hp", "freeze_enemy", "clear_hit_flags"],
    },
    {
        "op": "set_velocity",
        "title": "💨 瞬时速度与位移控制",
        "desc": "按当前朝向设置或叠加水平/垂直速度并立即推进坐标（安全钳制场地边界与地面）",
        "params": ["vx", "vy", "mode", "apply_now"],
    },
    {
        "op": "steer_velocity",
        "title": "🎮 十字键实时操控移动 (黑龙/浮空剑机制)",
        "desc": "每帧读取 $71 方向键实时控制水平与垂直位移",
        "params": ["speed_x", "speed_y", "allow_x", "allow_y"],
    },
    {
        "op": "teleport",
        "title": "🌀 瞬移定位 / 绕背 (树/户愚吕兄机制)",
        "desc": "瞬间传送到敌方身后/身前或自身前方/后方指定像素，自动场地钳制与转身",
        "params": ["mode", "dist", "auto_face"],
    },
    {
        "op": "spawn_clone_decoy",
        "title": "👥 幻影分身诱饵 / 延迟射箭",
        "desc": "生成 1:1 角色幻影分身，延迟结束后消失或转化为高速飞行道具",
        "params": ["dx", "dy", "vx", "vy", "delay", "slot", "action", "fire_vx", "fire_vy"],
    },
    {
        "op": "modify_vitals",
        "title": "💚 生命 / 灵力 / 吸蓝调控",
        "desc": "增减自身 HP/SP 或扣除全场敌方 SP（自动钳制 0..223）",
        "params": ["self_hp", "self_sp", "enemy_sp"],
    },
    {
        "op": "buff_aura",
        "title": "🔥 霸体与攻倍黑炎护体 (吃黑龙机制)",
        "desc": "开启 $64 bit 4 护体霸体、强化攻击倍率并可选喷发原版黑炎粒子",
        "params": ["set_armor", "atk_mult", "black_flame"],
    },
    {
        "op": "equip_body_bombs",
        "title": "装备随身炸弹",
        "desc": "charges=2 时装备两枚绕身炸弹。近战命中追加 bonus_damage 并消耗一枚。orbit_style 可选 spiked 或 spiked_depth，launch_on_hit 开启击飞，impact_style=dark_blast 开启分段爆炸与音效。",
        "params": ["bonus_damage", "charges", "orbit_style", "launch_on_hit", "impact_style"],
    },
    {
        "op": "switch_lane",
        "title": "原生换线",
        "desc": "结束地面脚本并进入原版换线状态。已经生成的子对象留在原线。",
        "params": [],
    },
    {
        "op": "flow_control",
        "title": "🎛️ 状态机流控 (play_voice / jump_kf / set_anim / set_flag / lane_shift / end_move)",
        "desc": "触发 Z80 语音、跳转关键帧（实现连打延长或命中确认派生）、切换动作、写标志位、切线位移或提前收招",
        "params": ["op-specific"],
    },
    {
        "op": "overcharge_spirit_gun",
        "title": "🔵 超极限蓄力灵丸 / 三连发 / 格挡推进 / 户愚吕弟硬抗对波",
        "desc": "轻按发射 3 连发灵丸；按住蓄力可突破原版 Lv8 上限将 SP 从满耗至空，凝结 80x80/96x96/128x128 超巨大灵丸！命中格挡持续推进削血不瞬爆，对撞户愚吕弟 100% 霸气爆发触发硬抗对波名场面直到空血 KO！",
        "params": ["sp_drain_per_frame", "triple_normal_shots", "cram_line", "guard_grind", "toguro_beam_clash", "max_grind_ticks"],
    },
    {
        "op": "nine_dragons_barrage",
        "title": "🐉 邪王炎杀·九龙波 (第二形态无视灵能·群龙乱舞追踪)",
        "desc": "消耗黑龙吸收第二形态（SUB_12）释放多条全龙躯原版 CRAM Line 2 黑龙（3~9 条可调，零 DMA 溢出），先以伪随机蛇形轨迹满屏盘旋乱舞，随后全员锁定敌方实时坐标扑杀轰炸！",
        "params": ["dragon_count", "stagger_frames", "damage_per_dragon", "chip_per_dragon", "consume_phase2", "cram_line"],
    },
]

# 6 Zero-Asset Ready-to-Use Hardcore Mechanic Presets!
SKILL_FORGE_PRESETS: dict[str, dict[str, Any]] = {
    "spirit_mirror_reflect": {
        "id": "spirit_mirror_reflect",
        "name": "灵光镜反冲",
        "recommended_motion": "632",
        "recommended_button": "A/B",
        "recommended_sp": 16,
        "recommended_anim_id": 165,
        "recommended_fx_sprite": "impact_burst",
        "desc": "社区呼声最高的幻海招牌机制！摆出灵光镜反冲架势，将进入前方 60px 内的敌方灵丸/灵光弹/手里剑/红球波原地反转归属并以 1.5x 速度反弹回去，同时返还 20 SP 并爆出反冲闪光！",
        "script": {
            "version": 1,
            "preset": "spirit_mirror_reflect",
            "desc": "灵光镜反冲：反冲窗口内反弹任意敌方飞行道具（1.5x 加速 + 反冲闪光 + 返还 20 SP）",
            "rules": [
                {
                    "when": {"type": "on_enter"},
                    "actions": [
                        {"op": "play_voice", "voice_slot": 2},
                        {"op": "spawn_fx_burst", "kind": "custom_burst", "dx": 20, "dy": -28, "slot": 3},
                    ],
                },
                {
                    "when": {"type": "kf_range", "min_kf": 0, "max_kf": 12},
                    "actions": [
                        {
                            "op": "reflect_projectiles",
                            "front_range": 62,
                            "back_range": 24,
                            "range_y": 68,
                            "speed_boost": "1.5x",
                            "negate_vy": True,
                            "sp_gain": 20,
                            "flash": True,
                            "set_flag": 0,
                        }
                    ],
                },
            ],
        },
    },
    "dual_reigun": {
        "id": "dual_reigun",
        "name": "双发灵丸连射",
        "recommended_motion": "626",
        "recommended_button": "B",
        "recommended_sp": 28,
        "recommended_anim_id": 164,
        "recommended_fx_sprite": "proj_orb",
        "desc": "分帧连续发射 2 发原版 CRAM Line 2 蓝青色强力灵丸（第 1 发 Lv4 牵制 + 第 2 发 Lv6 追击）！",
        "script": {
            "version": 1,
            "preset": "dual_reigun",
            "desc": "双发灵丸：关键帧 1 与关键帧 2 连续发射 2 发原版 CRAM Line 2 灵丸",
            "rules": [
                {
                    "when": {"type": "at_kf", "kf": 1, "tick": 0},
                    "actions": [
                        {"op": "play_voice", "voice_slot": 2},
                        {
                            "op": "spawn_projectile",
                            "dx": 28, "dy": -34, "vx": 6.5, "vy": 0.0,
                            "slot": 1, "fx_source": "rom_native", "rom_fx_anim": 3, "cram_line": 2,
                        },
                    ],
                },
                {
                    "when": {"type": "at_kf", "kf": 2, "tick": 0},
                    "actions": [
                        {
                            "op": "spawn_projectile",
                            "dx": 32, "dy": -34, "vx": 8.0, "vy": 0.0,
                            "slot": 2, "fx_source": "rom_native", "rom_fx_anim": 5, "cram_line": 2,
                        },
                    ],
                },
            ],
        },
    },
    "mega_spirit_wave_9": {
        "id": "mega_spirit_wave_9",
        "name": "九连扇形灵光弹",
        "recommended_motion": "226",
        "recommended_button": "B",
        "recommended_sp": 36,
        "recommended_anim_id": 167,
        "recommended_fx_sprite": "proj_orb",
        "desc": "超越原版 6 发上限！分 3 波齐射共 9 发原版蓝青灵光弹珠，广角扇形封锁全屏幕。",
        "script": {
            "version": 1,
            "preset": "mega_spirit_wave_9",
            "desc": "3 波 × 3 向 = 9 发扇形原版灵光弹（CRAM Line 2）",
            "rules": [
                {
                    "when": {"type": "on_enter"},
                    "actions": [{"op": "play_voice", "voice_slot": 2}],
                },
                {
                    "when": {"type": "at_kf", "kf": 1, "tick": 0},
                    "actions": [
                        {"op": "spawn_projectile", "dx": 24, "dy": -32, "vx": 8.0, "vy": 0.0,  "slot": "auto", "fx_source": "rom_native", "rom_fx_anim": 8, "cram_line": 2},
                        {"op": "spawn_projectile", "dx": 24, "dy": -32, "vx": 7.5, "vy": -2.5, "slot": "auto", "fx_source": "rom_native", "rom_fx_anim": 8, "cram_line": 2},
                        {"op": "spawn_projectile", "dx": 24, "dy": -32, "vx": 7.5, "vy": 2.5,  "slot": "auto", "fx_source": "rom_native", "rom_fx_anim": 8, "cram_line": 2},
                    ],
                },
                {
                    "when": {"type": "at_kf", "kf": 3, "tick": 0},
                    "actions": [
                        {"op": "spawn_projectile", "dx": 26, "dy": -32, "vx": 8.5, "vy": -1.25, "slot": "auto", "fx_source": "rom_native", "rom_fx_anim": 8, "cram_line": 2},
                        {"op": "spawn_projectile", "dx": 26, "dy": -32, "vx": 8.5, "vy": 1.25,  "slot": "auto", "fx_source": "rom_native", "rom_fx_anim": 8, "cram_line": 2},
                        {"op": "spawn_projectile", "dx": 26, "dy": -32, "vx": 7.0, "vy": -4.0,  "slot": "auto", "fx_source": "rom_native", "rom_fx_anim": 8, "cram_line": 2},
                    ],
                },
                {
                    "when": {"type": "at_kf", "kf": 5, "tick": 0},
                    "actions": [
                        {"op": "spawn_projectile", "dx": 28, "dy": -32, "vx": 9.0, "vy": 0.0,  "slot": "auto", "fx_source": "rom_native", "rom_fx_anim": 8, "cram_line": 2},
                        {"op": "spawn_projectile", "dx": 28, "dy": -32, "vx": 7.0, "vy": -5.0, "slot": "auto", "fx_source": "rom_native", "rom_fx_anim": 8, "cram_line": 2},
                        {"op": "spawn_projectile", "dx": 28, "dy": -32, "vx": 7.0, "vy": 4.0,  "slot": "auto", "fx_source": "rom_native", "rom_fx_anim": 8, "cram_line": 2},
                    ],
                },
            ],
        },
    },
    "counter_flash_stance": {
        "id": "counter_flash_stance",
        "name": "气钢当身瞬杀",
        "recommended_motion": "632",
        "recommended_button": "C",
        "recommended_sp": 20,
        "recommended_anim_id": 165,
        "recommended_fx_sprite": "impact_burst",
        "desc": "仙水式当身反击架势：受击瞬间抵消伤害、冻结攻击者 28 帧、瞬移至其背后并释放近身爆裂反击！",
        "script": {
            "version": 1,
            "preset": "counter_flash_stance",
            "desc": "当身反击：受击瞬间回血+冻敌+绕背+爆裂反击",
            "rules": [
                {
                    "when": {"type": "on_got_hit", "once_flag": 0},
                    "actions": [
                        {"op": "counter_strike", "refund_hp": 18, "freeze_enemy": 28, "clear_hit_flags": True},
                        {"op": "play_voice", "voice_slot": 4},
                        {"op": "teleport", "mode": "behind_enemy", "dist": 44, "auto_face": True},
                        {"op": "spawn_projectile", "dx": 18, "dy": -30, "vx": 5.5, "vy": 0.0, "slot": 1, "fx_source": "custom"},
                        {"op": "spawn_fx_burst", "kind": "hit_spark", "dx": 16, "dy": -32},
                    ],
                }
            ],
        },
    },
    "time_stop_barrage": {
        "id": "time_stop_barrage",
        "name": "亚空间时停绝杀",
        "recommended_motion": "2626",
        "recommended_button": "A",
        "recommended_sp": 120,
        "recommended_anim_id": 170,
        "recommended_fx_sprite": "proj_orb",
        "desc": "树式全屏时停 + 追踪弹幕超杀：瞬间冻结所有敌方 90 帧并放出两枚 Y 轴追踪灵弹与残影分身！",
        "script": {
            "version": 1,
            "preset": "time_stop_barrage",
            "desc": "全屏 90 帧时停 + 双追踪弹 + 残影夹击",
            "rules": [
                {
                    "when": {"type": "on_enter"},
                    "actions": [
                        {"op": "play_voice", "voice_slot": 7},
                        {"op": "time_stop_enemies", "frames": 90},
                        {"op": "spawn_fx_burst", "kind": "black_flame"},
                    ],
                },
                {
                    "when": {"type": "at_kf", "kf": 1, "tick": 0},
                    "actions": [
                        {"op": "spawn_projectile", "dx": 26, "dy": -44, "vx": 5.5, "vy": -1.0, "slot": 1, "fx_source": "custom", "homing_y": 0.25},
                        {"op": "spawn_projectile", "dx": 26, "dy": -18, "vx": 5.5, "vy": 1.0,  "slot": 2, "fx_source": "custom", "homing_y": 0.25},
                    ],
                },
            ],
        },
    },
    "triple_red_sphere": {
        "id": "triple_red_sphere",
        "name": "裂蹴三连红球波",
        "recommended_motion": "236",
        "recommended_button": "A/B/C",
        "recommended_sp": 16,
        "recommended_anim_id": 160,
        "recommended_fx_sprite": "proj_orb",
        "desc": "仙水裂蹴红球波硬核魔改！单次出脚踢出 3 颗独立分离的原版 CRAM Line 1 红球波（高速中路 + 抛物线上弧 + 低空扫荡），互不重叠、3 槽独立 VRAM、最高可连击 3 段！",
        "script": {
            "version": 1,
            "preset": "triple_red_sphere",
            "desc": "仙水裂蹴三连红球波：在踢脚帧错落踢出 3 颗空间完全分离的原版红球波（中路直冲 + 上弧抛物线 + 下路低飞）",
            "rules": [
                {
                    "when": {"type": "on_enter"},
                    "actions": [
                        {"op": "spawn_fx_burst", "kind": "dash_dust"},
                    ],
                },
                {
                    "when": {"type": "at_kf", "kf": 0, "tick": 1},
                    "actions": [
                        {"op": "play_voice", "voice_slot": 2},
                    ],
                },
                {
                    "when": {"type": "at_kf", "kf": 3, "tick": 0},
                    "actions": [
                        {"op": "spawn_fx_burst", "kind": "hit_spark", "dx": 30, "dy": -46},
                        {"op": "spawn_projectile", "dx": 42, "dy": -34, "vx": 7.75, "vy": 0.0,   "slot": 1, "fx_source": "rom_native", "rom_fx_anim": 20, "cram_line": 1},
                    ],
                },
                {
                    "when": {"type": "at_kf", "kf": 3, "tick": 3},
                    "actions": [
                        {"op": "spawn_projectile", "dx": 28, "dy": -52, "vx": 6.5,  "vy": -1.25, "gravity": 0.06, "slot": 2, "fx_source": "rom_native", "rom_fx_anim": 21, "cram_line": 1},
                    ],
                },
                {
                    "when": {"type": "at_kf", "kf": 3, "tick": 6},
                    "actions": [
                        {"op": "spawn_projectile", "dx": 20, "dy": -12, "vx": 5.5,  "vy": 0.0,   "slot": 3, "fx_source": "rom_native", "rom_fx_anim": 22, "cram_line": 1},
                    ],
                },
            ],
        },
    },
    "overcharge_reigun_triple": {
        "id": "overcharge_reigun_triple",
        "name": "超极限蓄力大灵丸 & 三连灵丸",
        "recommended_motion": "236",
        "recommended_button": "A/B/C",
        "recommended_sp": 4,
        "recommended_anim_id": 164,
        "recommended_fx_sprite": "proj_orb",
        "desc": "浦饭幽助暗黑武术会觉醒版灵丸！轻按 ↓↘→+A/B 瞬发 3 发蓝青灵丸连射；长按可将灵力从满耗至空、突破原版 Lv8 上限蓄出 128×128 巨型灵丸，命中格挡持续推进掉血不瞬爆，与户愚吕弟 100% 终极必杀对撞时触发硬抗掉血至空血 KO 经典名场面！",
        "script": {
            "version": 1,
            "preset": "overcharge_reigun_triple",
            "desc": "轻按三发灵丸 + 满气耗空超极限巨型灵丸 + 格挡持续推进掉血 + 户愚吕弟 100% 终极必杀硬抗至空血",
            "rules": [
                {
                    "when": {"type": "always"},
                    "actions": [
                        {
                            "op": "overcharge_spirit_gun",
                            "sp_drain_per_frame": 2,
                            "triple_normal_shots": True,
                            "cram_line": 2,
                            "guard_grind": True,
                            "toguro_beam_clash": True,
                            "max_grind_ticks": 46,
                        }
                    ],
                }
            ],
        },
    },
    "nine_dragons_barrage": {
        "id": "nine_dragons_barrage",
        "name": "邪王炎杀·九龙波",
        "recommended_motion": "2626",
        "recommended_button": "A/B",
        "recommended_sp": 0,
        "recommended_anim_id": 166,
        "recommended_fx_sprite": "proj_orb",
        "desc": "飞影吸收黑龙波进入第二形态后，无视灵能再放一次终极黑龙波！一口气解放九条全龙躯黑龙在全场随机盘旋游走，随后全部锁定敌方扑杀轰炸！",
        "script": {
            "version": 1,
            "preset": "nine_dragons_barrage",
            "desc": "第二形态无视灵能解放九条黑龙：先随机蛇形盘旋，再全员锁定追踪敌方轰炸",
            "rules": [
                {
                    "when": {"type": "always"},
                    "actions": [
                        {
                            "op": "nine_dragons_barrage",
                            "dragon_count": 9,
                            "stagger_frames": 9,
                            "damage_per_dragon": 14,
                            "chip_per_dragon": 3,
                            "consume_phase2": True,
                            "cram_line": 2,
                        }
                    ],
                }
            ],
        },
    },
    "steerable_dragon_absorb": {
        "id": "steerable_dragon_absorb",
        "name": "🐉 四向遥控召唤·自吸收觉醒",
        "recommended_motion": "626",
        "recommended_button": "A",
        "recommended_sp": 128,
        "recommended_anim_id": 170,
        "recommended_fx_sprite": "slash_wave",
        "desc": "彻底告别站桩乱舞模板大招！召唤玩家十字键四向自由遥控的多段穿透召唤体（存在 150 帧、每 7 帧穿透连咬）；将其拉回撞入自身可触发「吃龙觉醒」（+36HP / +60SP / 4 秒霸体 + 2.0× 实时攻击力翻倍）！",
        "script": {
            "version": 1,
            "preset": "steerable_dragon_absorb",
            "desc": "四向十字键遥控穿透召唤体 + 拉回自吸收进入 4 秒 2.0× 攻击霸体觉醒形态",
            "rules": [
                {
                    "when": {"type": "at_kf", "kf": 0, "tick": 0},
                    "actions": [
                        {"op": "set_velocity", "vx": 0.0, "vy": 0.0, "mode": "set", "apply_now": True},
                        {"op": "time_stop_enemies", "frames": 16},
                        {"op": "camera_shake", "frames": 6, "amplitude": 180},
                    ],
                },
                {
                    "when": {"type": "at_kf", "kf": 0, "tick": 1},
                    "actions": [
                        {"op": "play_voice", "voice_slot": 6},
                    ],
                },
                {
                    "when": {"type": "at_kf", "kf": 1, "tick": 0},
                    "actions": [
                        {
                            "op": "spawn_projectile",
                            "dx": 38, "dy": -36, "vx": 3.8, "vy": -0.4,
                            "slot": 1, "fx_source": "custom", "cram_line": 2,
                            "pierce": True, "die_on_anim_end": False,
                            "steer_mode": "4way", "steer_accel": 0.42, "max_speed": 5.5,
                            "multi_hit_interval": 7, "lifetime": 150,
                            "trail_spark": True, "self_absorb": True,
                        },
                        {"op": "spawn_fx_burst", "kind": "custom_burst", "dx": 38, "dy": -36, "slot": 3},
                        {"op": "camera_shake", "frames": 12, "amplitude": 360},
                    ],
                },
            ],
        },
    },
    "kickable_stake_setup": {
        "id": "kickable_stake_setup",
        "name": "⚡ 三距可踢设置物·阵地布桩",
        "recommended_motion": "236",
        "recommended_button": "B",
        "recommended_sp": 12,
        "recommended_anim_id": 164,
        "recommended_fx_sprite": "proj_orb",
        "desc": "仙水红球波级自交互体系！按住 ←(近 56px) / 松开(中 104px) / 按住 →(远 156px) 在场上布设浮空设置物（支持双物共存），用任意普攻/必杀击中可按 ↑/中/↓ 三角度 8.5 速爆射并返还 12 SP，还可配合「连锁引爆」全场爆破！",
        "script": {
            "version": 1,
            "preset": "kickable_stake_setup",
            "desc": "按 ←/中/→ 三距布设可斩踢/可连锁引爆的浮空设置物",
            "rules": [
                {
                    "when": {"type": "at_kf", "kf": 0, "tick": 1},
                    "actions": [{"op": "play_voice", "voice_slot": 2}],
                },
                {
                    "when": {"type": "on_dir_held", "dir": "B"},
                    "actions": [{"op": "set_flag", "flag": 1, "value": 1}],
                },
                {
                    "when": {"type": "on_dir_held", "dir": "F"},
                    "actions": [{"op": "set_flag", "flag": 2, "value": 1}],
                },
                {
                    "when": {"type": "on_flag", "flag": 1, "value": 1, "once_flag": 0},
                    "actions": [
                        {
                            "op": "spawn_projectile",
                            "dx": 56, "dy": -30, "vx": 0.0, "vy": 0.0,
                            "slot": 2, "fx_source": "custom", "cram_line": 2,
                            "die_on_anim_end": False, "burst_on_hit": True,
                            "lifetime": 220, "kickable": True, "kick_vx": 8.5,
                        }
                    ],
                },
                {
                    "when": {"type": "on_flag", "flag": 2, "value": 1, "once_flag": 0},
                    "actions": [
                        {
                            "op": "spawn_projectile",
                            "dx": 156, "dy": -30, "vx": 0.0, "vy": 0.0,
                            "slot": 3, "fx_source": "custom", "cram_line": 2,
                            "die_on_anim_end": False, "burst_on_hit": True,
                            "lifetime": 220, "kickable": True, "kick_vx": 8.5,
                        }
                    ],
                },
                {
                    "when": {"type": "at_kf", "kf": 1, "tick": 0, "once_flag": 0},
                    "actions": [
                        {
                            "op": "spawn_projectile",
                            "dx": 104, "dy": -30, "vx": 0.0, "vy": 0.0,
                            "slot": 2, "fx_source": "custom", "cram_line": 2,
                            "die_on_anim_end": False, "burst_on_hit": True,
                            "lifetime": 220, "kickable": True, "kick_vx": 8.5,
                        }
                    ],
                },
            ],
        },
    },
    "stake_chain_detonate": {
        "id": "stake_chain_detonate",
        "name": "🌩️ 场上设置物连锁引爆",
        "recommended_motion": "22",
        "recommended_button": "B",
        "recommended_sp": 18,
        "recommended_anim_id": 166,
        "recommended_fx_sprite": "sky_pillar",
        "desc": "与「可踢设置物」联动！场上存在已布设道具时，瞬间将其全部同步引爆为高压落柱并触发震屏爆响；空场时自动在前方 92px 降下 12 帧预警落柱！",
        "script": {
            "version": 1,
            "preset": "stake_chain_detonate",
            "desc": "全场设置物同步引爆为高压天雷柱（空场自动回退为前方预警落柱）",
            "rules": [
                {
                    "when": {"type": "at_kf", "kf": 0, "tick": 1},
                    "actions": [{"op": "play_voice", "voice_slot": 3}],
                },
                {
                    "when": {"type": "at_kf", "kf": 1, "tick": 0},
                    "actions": [
                        {
                            "op": "detonate_stakes",
                            "fx_mode": "sky_pillar",
                            "launch_vx": 7.5,
                            "homing_y": 0.35,
                            "sound": "explosion",
                            "shake_frames": 10,
                            "shake_amp": 280,
                            "set_flag": 0,
                        }
                    ],
                },
                {
                    "when": {"type": "at_kf", "kf": 1, "tick": 1, "once_flag": 0},
                    "actions": [
                        {
                            "op": "spawn_projectile",
                            "dx": 92, "dy": -26, "vx": 0.0, "vy": 0.0,
                            "slot": 2, "fx_source": "custom", "cram_line": 2,
                            "die_on_anim_end": True, "arm_frames": 12,
                        },
                        {"op": "camera_shake", "frames": 6, "amplitude": 180},
                    ],
                },
            ],
        },
    },
    "true_parry_counter": {
        "id": "true_parry_counter",
        "name": "⚔️ 原生弹刀当身 + 1.5× 反波",
        "recommended_motion": "632",
        "recommended_button": "A",
        "recommended_sp": 14,
        "recommended_anim_id": 165,
        "recommended_fx_sprite": "blink_column",
        "desc": "真正的仙水级 $A300 金属弹刀架势！① 敌方近身攻击触发零伤清脆弹刀 + 冻敌 32 帧 + 瞬移绕背反杀 (+16 SP)；② 敌方飞行道具自动 1.5× 速反冲 (+20 SP)！（挂载时自动为首帧补齐原生弹刀防御框）",
        "script": {
            "version": 1,
            "preset": "true_parry_counter",
            "desc": "原生 $A300 弹刀当身（零伤冻敌绕背反击）+ 1.5× 飞行道具反冲双防反架势",
            "rules": [
                {
                    "when": {"type": "at_kf", "kf": 0, "tick": 1},
                    "actions": [
                        {"op": "play_voice", "voice_slot": 5},
                        {"op": "spawn_fx_burst", "kind": "custom_burst", "dx": 16, "dy": -26, "slot": 3},
                    ],
                },
                {
                    "when": {"type": "on_got_hit", "once_flag": 0},
                    "actions": [
                        {"op": "counter_strike", "refund_hp": 0, "freeze_enemy": 32, "clear_hit_flags": True},
                        {"op": "modify_vitals", "self_hp": 0, "self_sp": 16, "enemy_sp": 0},
                        {"op": "play_voice", "voice_slot": 5},
                        {"op": "teleport", "mode": "behind_enemy", "dist": 34, "auto_face": True},
                        {"op": "spawn_projectile", "dx": 18, "dy": -30, "vx": 6.0, "vy": 0.0, "slot": 1, "fx_source": "custom"},
                        {"op": "camera_shake", "frames": 7, "amplitude": 240},
                    ],
                },
                {
                    "when": {"type": "kf_range", "min_kf": 0, "max_kf": 1},
                    "actions": [
                        {
                            "op": "reflect_projectiles",
                            "front_range": 66, "back_range": 24, "range_y": 70,
                            "speed_boost": "1.5x", "negate_vy": True,
                            "sp_gain": 20, "flash": True, "set_flag": 2,
                        }
                    ],
                },
            ],
        },
    },
    "orbit_body_bombs": {
        "id": "orbit_body_bombs",
        "name": "💣 双弹绕身·近战爆破击飞",
        "recommended_motion": "22",
        "recommended_button": "A",
        "recommended_sp": 16,
        "recommended_anim_id": 167,
        "recommended_fx_sprite": "heal_pillar",
        "desc": "取代平庸回血槽！在角色周身召唤两枚带前后深度遮挡旋转的暗黑尖刺炸弹，下次近战命中自动消耗一枚触发追加高伤 + 原生爆破音效 + 击飞浮空！",
        "script": {
            "version": 1,
            "preset": "orbit_body_bombs",
            "desc": "装备两枚带前后深度遮挡旋转的随身炸弹，近战命中引爆追加伤害并击飞",
            "rules": [
                {
                    "when": {"type": "at_kf", "kf": 0, "tick": 1},
                    "actions": [{"op": "play_voice", "voice_slot": 7}],
                },
                {
                    "when": {"type": "at_kf", "kf": 1, "tick": 0, "once_flag": 0},
                    "actions": [
                        {
                            "op": "equip_body_bombs",
                            "bonus_damage": 10,
                            "charges": 2,
                            "orbit_style": "spiked_depth",
                            "launch_on_hit": True,
                            "impact_style": "dark_blast",
                        },
                        {"op": "camera_shake", "frames": 4, "amplitude": 140},
                    ],
                },
            ],
        },
    },
    "decoy_lane_switch": {
        "id": "decoy_lane_switch",
        "name": "👥 残影延迟射弹 + 原生换线",
        "recommended_motion": "22",
        "recommended_button": "C",
        "recommended_sp": 20,
        "recommended_anim_id": 167,
        "recommended_fx_sprite": "blink_column",
        "desc": "户愚吕兄假身 × 幽白双线系统结合！在原战线留下 1:1 实体残影（24 帧后向原线发射高速弹），本体同步执行原生换线切入另一条战线实现跨线夹击！",
        "script": {
            "version": 1,
            "preset": "decoy_lane_switch",
            "desc": "原战线留延迟开火 1:1 实体残影 + 本体原生换线切线",
            "rules": [
                {
                    "when": {"type": "at_kf", "kf": 0, "tick": 1},
                    "actions": [{"op": "play_voice", "voice_slot": 7}],
                },
                {
                    "when": {"type": "at_kf", "kf": 1, "tick": 0},
                    "actions": [
                        {
                            "op": "spawn_clone_decoy",
                            "dx": 0, "dy": 0, "vx": 0.0, "vy": 0.0,
                            "delay": 24, "slot": 1,
                            "action": "fire", "fire_vx": 7.2, "fire_vy": 0.0,
                        },
                        {"op": "spawn_fx_burst", "kind": "dash_dust", "dx": 16, "dy": -24, "slot": 3},
                        {"op": "switch_lane"},
                    ],
                },
            ],
        },
    },
}


def _f1616(val: float) -> int:
    clamped = max(-16.0, min(16.0, float(val)))
    return int(round(clamped * 65536.0)) & 0xFFFFFFFF


def _clamp_int(val: Any, lo: int, hi: int, default: int) -> int:
    try:
        return max(lo, min(hi, int(val)))
    except (TypeError, ValueError):
        return default


def _clamp_float(val: Any, lo: float, hi: float, default: float) -> float:
    try:
        return max(lo, min(hi, float(val)))
    except (TypeError, ValueError):
        return default


VALID_WHEN_TYPES = {c["type"] for c in SKILL_FORGE_CONDITIONS}
VALID_ACTION_OPS = {
    "reflect_projectiles",
    "spawn_projectile",
    "detonate_stakes",
    "spawn_fx_burst",
    "camera_shake",
    "time_stop_enemies",
    "counter_strike",
    "set_velocity",
    "steer_velocity",
    "teleport",
    "spawn_clone_decoy",
    "modify_vitals",
    "buff_aura",
    "lane_shift",
    "switch_lane",
    "equip_body_bombs",
    "play_voice",
    "jump_kf",
    "set_anim",
    "set_flag",
    "end_move",
    "overcharge_spirit_gun",
    "hold_charge_beam",
    "nine_dragons_barrage",
}


def validate_and_normalize_skill_script(script: dict[str, Any] | None) -> dict[str, Any]:
    """Validate and sanitize a declarative `custom_script` JSON payload so unsafe 68000 code is impossible."""
    if not isinstance(script, dict):
        return copy.deepcopy(SKILL_FORGE_PRESETS["spirit_mirror_reflect"]["script"])

    preset_id = str(script.get("preset") or "").strip()
    if preset_id in SKILL_FORGE_PRESETS and not script.get("rules"):
        return copy.deepcopy(SKILL_FORGE_PRESETS[preset_id]["script"])

    raw_rules = script.get("rules")
    if not isinstance(raw_rules, list):
        raise ValueError("custom_script.rules 必须为规则列表")
    if len(raw_rules) > 16:
        raise ValueError(f"单个 custom_script 最多支持 16 条规则（当前 {len(raw_rules)} 条）")

    norm_rules: list[dict[str, Any]] = []
    for ri, rr in enumerate(raw_rules):
        if not isinstance(rr, dict):
            raise ValueError(f"规则 #{ri} 必须为对象")
        when = rr.get("when")
        if not isinstance(when, dict):
            when = {"type": "always"}
        wtype = str(when.get("type", "always")).strip()
        if wtype not in VALID_WHEN_TYPES:
            raise ValueError(f"规则 #{ri} 未知条件类型 when.type={wtype!r} (支持: {sorted(VALID_WHEN_TYPES)})")

        nw: dict[str, Any] = {"type": wtype}
        if "once_flag" in when and when["once_flag"] is not None:
            nw["once_flag"] = _clamp_int(when["once_flag"], 0, 7, 0)
        if wtype == "at_kf":
            nw["kf"] = _clamp_int(when.get("kf"), 0, 63, 0)
            nw["tick"] = _clamp_int(when.get("tick"), 0, 63, 0)
        elif wtype == "kf_range":
            lo = _clamp_int(when.get("min_kf"), 0, 63, 0)
            hi = _clamp_int(when.get("max_kf"), lo, 63, max(lo, 6))
            nw["min_kf"] = lo
            nw["max_kf"] = hi
            if when.get("every_n") is not None:
                nw["every_n"] = _clamp_int(when.get("every_n"), 1, 32, 1)
        elif wtype == "on_clean_hit":
            nw["kf"] = _clamp_int(when.get("kf"), 0, 63, 1)
            if when.get("include_launch") is True:
                nw["include_launch"] = True
        elif wtype == "on_button_press":
            btn = str(when.get("buttons", "A_OR_B")).strip().upper()
            if btn == "A/B":
                btn = "A_OR_B"
            if btn not in ("A", "B", "C", "A_OR_B", "ANY"):
                btn = "A_OR_B"
            nw["buttons"] = btn
        elif wtype == "on_dir_held":
            dr = str(when.get("dir", "F")).strip().upper()
            if dr not in ("U", "D", "L", "R", "F", "B"):
                dr = "F"
            nw["dir"] = dr
        elif wtype == "on_flag":
            nw["flag"] = _clamp_int(when.get("flag"), 0, 7, 0)
            nw["value"] = 1 if _clamp_int(when.get("value"), 0, 1, 1) else 0

        raw_acts = rr.get("actions")
        if not isinstance(raw_acts, list) or not raw_acts:
            raise ValueError(f"规则 #{ri} 必须至少包含 1 个 action")
        if len(raw_acts) > 8:
            raise ValueError(f"规则 #{ri} 最多支持 8 个 actions（当前 {len(raw_acts)} 个）")

        norm_acts: list[dict[str, Any]] = []
        for ai, ra in enumerate(raw_acts):
            if not isinstance(ra, dict):
                raise ValueError(f"规则 #{ri} action #{ai} 必须为对象")
            op = str(ra.get("op", "")).strip()
            if op not in VALID_ACTION_OPS:
                raise ValueError(f"规则 #{ri} action #{ai} 未知原语 op={op!r} (支持: {sorted(VALID_ACTION_OPS)})")

            na: dict[str, Any] = {"op": op}
            if op == "reflect_projectiles":
                na["front_range"] = _clamp_int(ra.get("front_range"), 8, 160, 62)
                na["back_range"] = _clamp_int(ra.get("back_range"), 0, 120, 24)
                na["range_y"] = _clamp_int(ra.get("range_y"), 16, 160, 68)
                sb = str(ra.get("speed_boost", "1.5x")).strip().lower()
                if sb not in ("1.0x", "1.25x", "1.5x", "2.0x"):
                    sb = "1.5x"
                na["speed_boost"] = sb
                na["negate_vy"] = bool(ra.get("negate_vy", True))
                na["sp_gain"] = _clamp_int(ra.get("sp_gain"), 0, 223, 20)
                na["flash"] = bool(ra.get("flash", True))
                if ra.get("set_flag") is not None:
                    na["set_flag"] = _clamp_int(ra.get("set_flag"), 0, 7, 0)
            elif op == "spawn_projectile":
                na["dx"] = _clamp_int(ra.get("dx"), -160, 160, 24)
                na["dy"] = _clamp_int(ra.get("dy"), -140, 80, -32)
                na["vx"] = _clamp_float(ra.get("vx"), -16.0, 16.0, 6.5)
                na["vy"] = _clamp_float(ra.get("vy"), -16.0, 16.0, 0.0)
                sl = ra.get("slot", "auto")
                na["slot"] = "auto" if str(sl).lower() == "auto" else _clamp_int(sl, 1, 3, 1)
                fxs = str(ra.get("fx_source", "custom")).strip().lower()
                na["fx_source"] = "rom_native" if fxs == "rom_native" else "custom"
                na["rom_fx_anim"] = _clamp_int(ra.get("rom_fx_anim"), 0, 35, 3)
                na["cram_line"] = _clamp_int(ra.get("cram_line"), 1, 3, 2)
                na["gravity"] = _clamp_float(ra.get("gravity"), -2.0, 2.0, 0.0)
                na["homing_y"] = _clamp_float(ra.get("homing_y"), 0.0, 1.5, 0.0)
                na["pierce"] = bool(ra.get("pierce", False))
                na["die_on_anim_end"] = bool(ra.get("die_on_anim_end", False))
                if fxs == "custom" and ra.get("arm_frames"):
                    na["arm_frames"] = _clamp_int(ra["arm_frames"], 1, 60, 16)
                if fxs == "custom" and not na["pierce"] and ra.get("burst_on_hit"):
                    na["burst_on_hit"] = True
                if fxs == "custom" and ra.get("burst_on_ground"):
                    na["burst_on_ground"] = True
                if ra.get("finisher") and na["fx_source"] == "custom":
                    na["finisher"] = True
                    na["slot"] = 3
                sm = str(ra.get("steer_mode", "none")).strip().lower()
                if sm in ("vertical", "4way"):
                    na["steer_mode"] = sm
                    na["steer_accel"] = _clamp_float(ra.get("steer_accel"), 0.05, 1.5, 0.35)
                    na["max_speed"] = _clamp_float(ra.get("max_speed"), 1.0, 10.0, 5.5)
                mhi = _clamp_int(ra.get("multi_hit_interval"), 0, 30, 0)
                if mhi > 0:
                    na["multi_hit_interval"] = mhi
                lft = _clamp_int(ra.get("lifetime"), 0, 255, 0)
                if lft > 0:
                    na["lifetime"] = lft
                if ra.get("trail_spark"):
                    na["trail_spark"] = True
                if ra.get("self_absorb"):
                    na["self_absorb"] = True
                if ra.get("kickable"):
                    na["kickable"] = True
                    na["kick_vx"] = _clamp_float(ra.get("kick_vx"), 3.0, 12.0, 8.5)
            elif op == "detonate_stakes":
                fm = str(ra.get("fx_mode", "sky_pillar")).strip().lower()
                if fm not in ("sky_pillar", "impact_burst", "homing_bolt"):
                    fm = "sky_pillar"
                na["fx_mode"] = fm
                na["launch_vx"] = _clamp_float(ra.get("launch_vx"), 3.0, 12.0, 7.5)
                na["homing_y"] = _clamp_float(ra.get("homing_y"), 0.0, 1.5, 0.35)
                na["sound"] = "none" if str(ra.get("sound", "explosion")).strip().lower() == "none" else "explosion"
                na["shake_frames"] = _clamp_int(ra.get("shake_frames"), 0, 24, 10)
                na["shake_amp"] = _clamp_int(ra.get("shake_amp"), 32, 512, 256)
                if ra.get("set_flag") is not None:
                    na["set_flag"] = _clamp_int(ra.get("set_flag"), 0, 7, 0)
            elif op == "spawn_fx_burst":
                kd = str(ra.get("kind", "custom_burst")).strip().lower()
                if kd not in ("custom_burst", "bomb_wave", "skill_sprite", "super_impact", "hit_spark", "dash_dust", "ground_dust", "black_flame"):
                    kd = "custom_burst"
                na["kind"] = kd
                na["dx"] = _clamp_int(ra.get("dx"), -160, 160, 20)
                na["dy"] = _clamp_int(ra.get("dy"), -140, 80, -28)
                na["slot"] = 3 if kd in ("bomb_wave", "super_impact") else _clamp_int(ra.get("slot"), 1, 3, 3)
                if kd in ("custom_burst", "bomb_wave", "super_impact") and ra.get("sound") == "explosion":
                    na["sound"] = "explosion"
                    if ra.get("sound_delay"):
                        na["sound_delay"] = _clamp_int(ra["sound_delay"], 1, 6, 2)
            elif op == "camera_shake":
                na["frames"] = _clamp_int(ra.get("frames"), 1, 32, 8)
                na["amplitude"] = _clamp_int(ra.get("amplitude"), 32, 768, 256)
            elif op == "time_stop_enemies":
                na["frames"] = _clamp_int(ra.get("frames"), 1, 255, 60)
            elif op == "counter_strike":
                na["refund_hp"] = _clamp_int(ra.get("refund_hp"), 0, 120, 16)
                na["freeze_enemy"] = _clamp_int(ra.get("freeze_enemy"), 0, 255, 24)
                na["clear_hit_flags"] = bool(ra.get("clear_hit_flags", True))
            elif op == "set_velocity":
                na["vx"] = _clamp_float(ra.get("vx"), -16.0, 16.0, 3.0)
                na["vy"] = _clamp_float(ra.get("vy"), -16.0, 16.0, 0.0)
                na["mode"] = "add" if str(ra.get("mode", "set")).lower() == "add" else "set"
                na["apply_now"] = bool(ra.get("apply_now", True))
            elif op == "steer_velocity":
                na["speed_x"] = _clamp_float(ra.get("speed_x"), 0.0, 10.0, 2.5)
                na["speed_y"] = _clamp_float(ra.get("speed_y"), 0.0, 10.0, 2.0)
                na["allow_x"] = bool(ra.get("allow_x", True))
                na["allow_y"] = bool(ra.get("allow_y", True))
            elif op == "teleport":
                md = str(ra.get("mode", "behind_enemy")).strip().lower()
                if md not in ("behind_enemy", "front_of_enemy", "forward", "back"):
                    md = "behind_enemy"
                na["mode"] = md
                na["dist"] = _clamp_int(ra.get("dist"), 8, 220, 48)
                na["auto_face"] = bool(ra.get("auto_face", True))
            elif op == "spawn_clone_decoy":
                na["dx"] = _clamp_int(ra.get("dx"), -140, 140, 0)
                na["dy"] = _clamp_int(ra.get("dy"), -120, 40, 0)
                na["vx"] = _clamp_float(ra.get("vx"), -10.0, 10.0, -1.5)
                na["vy"] = _clamp_float(ra.get("vy"), -10.0, 10.0, 0.0)
                na["delay"] = _clamp_int(ra.get("delay"), 4, 60, 16)
                na["slot"] = _clamp_int(ra.get("slot"), 1, 2, 1)
                na["action"] = "fire" if str(ra.get("action", "vanish")).lower() == "fire" else "vanish"
                na["fire_vx"] = _clamp_float(ra.get("fire_vx"), -14.0, 14.0, 6.5)
                na["fire_vy"] = _clamp_float(ra.get("fire_vy"), -14.0, 14.0, 0.0)
            elif op == "modify_vitals":
                na["self_hp"] = _clamp_int(ra.get("self_hp"), -223, 223, 0)
                na["self_sp"] = _clamp_int(ra.get("self_sp"), -223, 223, 0)
                na["enemy_sp"] = _clamp_int(ra.get("enemy_sp"), -223, 223, 0)
            elif op == "equip_body_bombs":
                na["bonus_damage"] = _clamp_int(ra.get("bonus_damage"), 1, 40, 18)
                if ra.get("charges")==2:
                    na["charges"] = 2
                    if ra.get("orbit_style") in ("spiked", "spiked_depth"):
                        na["orbit_style"] = ra["orbit_style"]
                    if ra.get("launch_on_hit") is True:
                        na["launch_on_hit"] = True
                    if ra.get("impact_style") == "dark_blast":
                        na["impact_style"] = "dark_blast"
            elif op == "buff_aura":
                na["set_armor"] = bool(ra.get("set_armor", True))
                na["atk_mult"] = _clamp_int(ra.get("atk_mult"), 1, 2, 1)
                na["black_flame"] = bool(ra.get("black_flame", False))
            elif op == "lane_shift":
                na["delta"] = _clamp_int(ra.get("delta"), -32, 32, -8)
            elif op == "play_voice":
                na["voice_slot"] = _clamp_int(ra.get("voice_slot"), 0, 7, 2)
            elif op == "jump_kf":
                na["kf"] = _clamp_int(ra.get("kf"), 0, 63, 0)
            elif op == "set_anim":
                na["anim_id"] = _clamp_int(ra.get("anim_id"), 0, 190, 160)
            elif op == "set_flag":
                na["flag"] = _clamp_int(ra.get("flag"), 0, 7, 0)
                na["value"] = 1 if _clamp_int(ra.get("value"), 0, 1, 1) else 0
            elif op == "end_move":
                pass
            elif op in ("overcharge_spirit_gun", "hold_charge_beam"):
                # Generic character-agnostic hold-to-charge + guard-grind + beam-clash primitive
                # (`overcharge_spirit_gun` kept 100% backward-compatible with `mod_yusuke_awakened`!)
                na["op"] = "overcharge_spirit_gun"
                na["sp_drain_per_frame"] = _clamp_int(ra.get("sp_drain_per_frame"), 1, 6, 2)
                na["triple_normal_shots"] = bool(ra.get("triple_normal_shots", ra.get("tap_triple_shots", True)))
                na["cram_line"] = _clamp_int(ra.get("cram_line"), 1, 3, 2)
                na["guard_grind"] = bool(ra.get("guard_grind", True))
                na["toguro_beam_clash"] = bool(ra.get("toguro_beam_clash", ra.get("beam_clash", True)))
                na["max_grind_ticks"] = _clamp_int(ra.get("max_grind_ticks"), 12, 64, 46)
            elif op == "nine_dragons_barrage":
                na["dragon_count"] = _clamp_int(ra.get("dragon_count"), 3, 9, 9)
                na["stagger_frames"] = _clamp_int(ra.get("stagger_frames"), 2, 12, 7)
                na["damage_per_dragon"] = _clamp_int(ra.get("damage_per_dragon"), 4, 40, 14)
                na["chip_per_dragon"] = _clamp_int(ra.get("chip_per_dragon"), 1, 12, 3)
                na["consume_phase2"] = bool(ra.get("consume_phase2", True))
                na["cram_line"] = _clamp_int(ra.get("cram_line"), 1, 3, 2)
            norm_acts.append(na)

        norm_rules.append({"when": nw, "actions": norm_acts})

    normalized = {
        "version": SKILL_FORGE_VERSION,
        "preset": preset_id,
        "desc": str(script.get("desc") or "").strip()[:240],
        "rules": norm_rules,
    }
    if script.get("body_bombs_from_kf") is not None:
        normalized["body_bombs_from_kf"] = _clamp_int(script["body_bombs_from_kf"], 0, 63, 0)
    return normalized


# Estimated VRAM tile footprint of each custom FX slot (slot 1: 0x40..0x57 = 24t; slot 2: 0x58..0x6F = 24t; slot 3: 0x70.. = 48t+)
_FX_EST_TILES: dict[str, int] = {
    k: (sp["w"] // 8) * (sp["h"] // 8) for k, sp in FX_SPEC_BY_KEY.items()
}


def lint_skill_script(
    skill_key: str,
    sk: dict[str, Any],
    *,
    animations: dict[str, list[dict[str, Any]]] | None = None,
    fx_config: dict[str, Any] | None = None,
    hitboxes: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Static Mega Drive 68000/VDP hardware safety linter for any skill slot (especially `custom_script`).

    Catches 6 real battle-tested hardware traps BEFORE booting BizHawk:
      1. Ground skill bound to `214` (4P free-turnaround blocks ground 214 -> suggests `632`).
      2. `on_enter` running BOTH `play_voice` + `spawn_fx_burst` (native SFX clobbers `$A030` muting voice!).
      3. Multi-slot VRAM overlap (`slot=1`/`slot=2` each have 24 tiles `0x40..0x57` / `0x58..0x6F`; big >24t FX belongs in `slot=3`).
      4. `on_hit_confirm` spawning a projectile with `dx > 36` (spawns behind close enemy -> `0 dmg`).
      5. `at_kf(kf, tick)` unreachable because `kf >= len(kfs)` or `tick >= kfs[kf]["dur"]`.
      6. `on_got_hit` counter-stance bound to an animation whose keyframes lack native `guard_boxes` (`$A300` clash/parry layer).
    """
    issues: list[dict[str, Any]] = []
    if not isinstance(sk, dict) or not sk.get("enabled", True):
        return issues

    sk_name = str(sk.get("name") or skill_key)
    mot = str(sk.get("cmd_motion") or "")
    is_air = (skill_key == "air_barrage")

    # Trap 1: Ground `214` silently fails under 4P free-turnaround!
    if (not is_air) and mot == "214":
        issues.append({
            "code": "ground_214_blocked",
            "severity": "error",
            "skill_key": skill_key,
            "message": f"「{sk_name}」地面招式绑定了 214 (↓↙←)，在幽白 4P 自由转身机制下拉后即转身会导致搓招静默失效！请改用 632 (→↘↓) 或 226/22。",
        })

    if sk.get("behavior") != "custom_script":
        return issues

    try:
        sc = validate_and_normalize_skill_script(sk.get("script"))
    except Exception as exc:
        issues.append({"code": "script_invalid", "severity": "error", "skill_key": skill_key, "message": f"「{sk_name}」脚本语法错误: {exc}"})
        return issues

    rules = sc.get("rules") or []
    aid = str(sk.get("anim_id", 160))
    kfs = (animations or {}).get(aid) if isinstance(animations, dict) else None

    fx_key = str(sk.get("fx_sprite") or "proj_orb")
    sym = ((fx_config or {}).get("slot_symmetry") or {}).get(fx_key, "none")
    base_fx_tiles = _FX_EST_TILES.get(fx_key, 16)
    if sym == "hv_quad":
        base_fx_tiles = max(4, base_fx_tiles // 4)
    elif sym == "h_mirror":
        base_fx_tiles = max(4, base_fx_tiles // 2)

    slots_used: set[int] = set()
    big_slot_uses: list[tuple[int, int]] = []

    for ri, r in enumerate(rules):
        w = r.get("when") or {}
        wtype = w.get("type", "always")
        acts = r.get("actions") or []
        ops = [a.get("op") for a in acts]

        # Trap 2: on_enter voice + native FX burst clobbers $A030
        if wtype == "on_enter" and "play_voice" in ops and "spawn_fx_burst" in ops:
            burst_kinds = [a.get("kind") for a in acts if a.get("op") == "spawn_fx_burst"]
            if any(k in ("hit_spark", "dash_dust", "ground_dust", "black_flame") for k in burst_kinds):
                issues.append({
                    "code": "on_enter_voice_sfx_clobber",
                    "severity": "warning",
                    "skill_key": skill_key,
                    "rule_index": ri,
                    "message": f"「{sk_name}」规则 #{ri} 在 on_enter 同时调用 play_voice 与原版粒子 {burst_kinds}，原版粒子音效会覆盖 $A030 导致语音哑火！建议把 play_voice 移到 at_kf(kf=0, tick=1)。",
                })

        # Trap 5: at_kf(kf, tick) out-of-bounds against bound animation keyframes
        if wtype in ("at_kf", "on_clean_hit") and isinstance(kfs, list) and kfs:
            kf_i = int(w.get("kf", 0))
            tk_i = int(w.get("tick", 0))
            if kf_i >= len(kfs):
                issues.append({
                    "code": "at_kf_unreachable",
                    "severity": "error",
                    "skill_key": skill_key,
                    "rule_index": ri,
                    "message": f"「{sk_name}」规则 #{ri} 引用了 at_kf(kf={kf_i})，但动作 #{aid} 仅有 {len(kfs)} 个关键帧 (0..{len(kfs)-1})，该规则永不触发！",
                })
            else:
                dur = int(kfs[kf_i].get("dur", 1))
                if dur != 255 and tk_i >= dur:
                    issues.append({
                        "code": "at_kf_tick_unreachable",
                        "severity": "error",
                        "skill_key": skill_key,
                        "rule_index": ri,
                        "message": f"「{sk_name}」规则 #{ri} 设置了 at_kf(kf={kf_i}, tick={tk_i})，但动作 #{aid} 第 {kf_i} 帧时长仅 dur={dur} (有效 tick: 0..{max(0, dur-1)})，该规则永不触发！",
                    })

        for a in acts:
            op = a.get("op")
            decorative = op == "spawn_fx_burst" and a.get("kind") in ("skill_sprite", "super_impact")
            if skill_key != "super_storm" and (decorative or a.get("finisher")):
                issues.append({
                    "code": "super_fx_outside_super",
                    "severity": "error",
                    "skill_key": skill_key,
                    "message": "终极技的特效演出与倒地弹只能绑定到超杀槽。",
                })
            if decorative:
                sl = int(a["slot"])
                slots_used.add(sl)
                if sl in (1, 2) and base_fx_tiles > 24:
                    big_slot_uses.append((sl, base_fx_tiles))
            if op == "spawn_projectile":
                if wtype in ("on_hit_confirm", "on_clean_hit", "on_guard_or_hit") and int(a.get("dx", 28)) > 36:
                    issues.append({
                        "code": "hit_confirm_dx_too_far",
                        "severity": "warning",
                        "skill_key": skill_key,
                        "rule_index": ri,
                        "message": f"「{sk_name}」规则 #{ri} 在 {wtype} 贴身命中确认时发射投射物且 dx={a.get('dx')} > 36px，可能导致子弹刷在对手身后造成 0 伤害！建议 dx ≤ 28。",
                    })
                sl = a.get("slot", "auto")
                if sl in (1, 2, 3):
                    slots_used.add(int(sl))
                    est_t = 16 if a.get("fx_source") == "rom_native" else base_fx_tiles
                    if int(sl) in (1, 2) and est_t > 24:
                        big_slot_uses.append((int(sl), est_t))
                elif sl == "auto":
                    slots_used.update((1, 2, 3))
            elif op == "spawn_clone_decoy":
                sl = int(a.get("slot", 1))
                slots_used.add(sl)
                if sl in (1, 2):
                    big_slot_uses.append((sl, 44))

    # Trap 3: Multi-slot VRAM overlap (>24t FX on slot 1/2 while another slot is active)
    if len(slots_used) >= 2 and big_slot_uses:
        for sl, est_t in big_slot_uses:
            issues.append({
                "code": "vram_slot_overlap",
                "severity": "warning",
                "skill_key": skill_key,
                "message": f"「{sk_name}」多槽并发时在 slot={sl} 挂载了约 {est_t} tiles 的大特效（slot 1/2 独立 VRAM 区间上限为 24 tiles），可能踩穿相邻槽位导致花图！建议将大特效放到 slot=3，或在 fx_config 开启 symmetry='hv_quad'/'h_mirror'。",
            })
            break

    # Trap 6: on_got_hit counter stance without native guard_boxes ($A300) on bound animation
    uses_got_hit = any((r.get("when") or {}).get("type") == "on_got_hit" for r in rules)
    if uses_got_hit and isinstance(kfs, list) and kfs and isinstance(hitboxes, list) and hitboxes:
        has_guard_box = False
        for kf in kfs:
            hbs = int(kf.get("hb_slot", 0))
            if 0 <= hbs < len(hitboxes) and (hitboxes[hbs].get("guard_boxes") or []):
                has_guard_box = True
                break
        if not has_guard_box:
            issues.append({
                "code": "counter_missing_guard_box",
                "severity": "warning",
                "skill_key": skill_key,
                "message": f"「{sk_name}」使用了 on_got_hit 当身条件，但绑定动作 #{aid} 的判定框缺少 guard_boxes（$A300 弹刀层），受击时可能先被打断进受创动作！请给当身关键帧的 hb_slot 添加 guard_boxes。",
            })

    return issues


def lint_project_skills(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Run static hardware linter across ALL enabled skills in a project."""
    if data.get("project_kind") == "vanilla_mod" and data.get("vanilla_skill_mode") == "vanilla":
        return []
    skills = data.get("skills") or {}
    anims = data.get("animations") or {}
    fxc = data.get("fx_config") or {}
    hbs = data.get("hitboxes") if isinstance(data.get("hitboxes"), list) else None
    out: list[dict[str, Any]] = []
    for k, sk in skills.items():
        if isinstance(sk, dict):
            out.extend(lint_skill_script(k, sk, animations=anims, fx_config=fxc, hitboxes=hbs))
    return out


def _is_advanced_projectile(act: dict[str, Any]) -> bool:
    """Return True if a `spawn_projectile` action needs `sub_obj_forge_steerable`."""
    if not isinstance(act, dict) or act.get("op") != "spawn_projectile":
        return False
    return bool(
        act.get("steer_mode") in ("vertical", "4way")
        or int(act.get("multi_hit_interval") or 0) > 0
        or int(act.get("lifetime") or 0) > 0
        or act.get("trail_spark")
        or act.get("self_absorb")
        or act.get("kickable")
    )


def _skills_use_advanced_bolt(skills: dict[str, Any] | None) -> bool:
    if not isinstance(skills, dict):
        return False
    for sk in skills.values():
        if not isinstance(sk, dict) or not sk.get("enabled", True) or sk.get("behavior") != "custom_script":
            continue
        sc = sk.get("script")
        if not isinstance(sc, dict):
            continue
        for r in sc.get("rules") or []:
            for act in r.get("actions") or []:
                if _is_advanced_projectile(act):
                    return True
    return False


def _skills_use_self_absorb(skills: dict[str, Any] | None) -> bool:
    if not isinstance(skills, dict):
        return False
    for sk in skills.values():
        if not isinstance(sk, dict) or not sk.get("enabled", True) or sk.get("behavior") != "custom_script":
            continue
        sc = sk.get("script")
        if not isinstance(sc, dict):
            continue
        for r in sc.get("rules") or []:
            for act in r.get("actions") or []:
                if isinstance(act, dict) and act.get("op") == "spawn_projectile" and act.get("self_absorb"):
                    return True
    return False


def _skills_use_detonate_stakes(skills: dict[str, Any] | None) -> bool:
    if not isinstance(skills, dict):
        return False
    for sk in skills.values():
        if not isinstance(sk, dict) or not sk.get("enabled", True) or sk.get("behavior") != "custom_script":
            continue
        sc = sk.get("script")
        if not isinstance(sc, dict):
            continue
        for r in sc.get("rules") or []:
            for act in r.get("actions") or []:
                if isinstance(act, dict) and act.get("op") == "detonate_stakes":
                    return True
    return False


def _emit_play_voice_local(a: Any, voice_slot: int, voice_codes: list[int] | None) -> None:
    idx = max(0, min(7, int(voice_slot)))
    vcode = int(voice_codes[idx]) & 0xFF if (voice_codes is not None and idx < len(voice_codes)) else ((0x06 + idx) & 0xFF)
    a.emit(0x11FC, vcode, 0xA030)  # move.b #vcode, $a030.w


def _skills_use_overcharge(skills: dict[str, Any] | None) -> bool:
    if not isinstance(skills, dict):
        return False
    for sk in skills.values():
        if not isinstance(sk, dict) or not sk.get("enabled", True):
            continue
        if sk.get("behavior") != "custom_script":
            continue
        sc = sk.get("script")
        if not isinstance(sc, dict):
            continue
        for r in sc.get("rules") or []:
            for act in r.get("actions") or []:
                if isinstance(act, dict) and act.get("op") in ("overcharge_spirit_gun", "hold_charge_beam"):
                    return True
    return False


def _skills_use_nine_dragons(skills: dict[str, Any] | None) -> bool:
    if not isinstance(skills, dict):
        return False
    for sk in skills.values():
        if not isinstance(sk, dict) or not sk.get("enabled", True):
            continue
        if sk.get("behavior") != "custom_script":
            continue
        sc = sk.get("script")
        if not isinstance(sc, dict):
            continue
        for r in sc.get("rules") or []:
            for act in r.get("actions") or []:
                if isinstance(act, dict) and act.get("op") == "nine_dragons_barrage":
                    return True
    return False


def emit_overcharge_spirit_gun_helpers(a: Any) -> None:
    """Emit 68000 runtime helpers for `overcharge_spirit_gun` (~1.2KB total):
      - `sub_obj_mega_charge`: Live 11-tier growing fingertip charge orb (Lv1..Lv8 -> 80x80 -> 96x96 -> 128x128!)
      - `sub_obj_mega_reigun`: Colossal Overcharge Giant Spirit Gun with:
          * Younger Toguro 100% Ultimate (`State 0x49`) hard-tank beam struggle draining HP to 0 -> KO!
          * Guard-Grind continuous pushback + corner-pin + continuous chip damage + chip-KO breakthrough!
          * Devastating clean unblocked impact damage + `0x01FE36` mega detonation!
      - `forge_overcharge_tick`: Per-frame caster controller (SP drain 223->0, back/C cancel, tap=3-shot Rei-Gun,
          mid-charge=Lv2..Lv8 ROM Rei-Gun, overcharge=Lv9/10/11 Giant Rei-Gun!)
    """
    # =========================================================================
    # A. sub_obj_mega_charge (Slot 2 +$200: live growing fingertip charge orb)
    # =========================================================================
    a.label("sub_obj_mega_charge")
    a.emit_hex("4A 38 F5 50")           # tst.b $f550.w
    a.bmi("mgc_draw")
    a.emit_hex("4A 38 F5 5A")           # tst.b $f55a.w
    a.bne("mgc_draw")

    a.emit_hex("22 4D")                 # movea.l a5, a1
    a.emit_hex("93 FC 00 00 02 00")     # suba.l #$200, a1 (owner fighter)
    a.emit_hex("4A 69 00 04")           # tst.w $4(a1)
    a.beq("mgc_kill")
    a.emit_hex("0C 29 00 21 00 5D")     # cmpi.b #$21, $5D(a1)
    a.bne("mgc_kill")
    a.emit_hex("0C 29 00 04 00 59")     # cmpi.b #$04, $59(a1)
    a.bne("mgc_kill")

    a.emit_hex("52 2D 00 4F")           # addq.b #1, $4F(a5) (pulse counter)
    a.emit_hex("30 29 00 7C")           # move.w $7C(a1), d0 (charge 0..223)

    # Select (d0=meta_slot, d1=dx, d2=dy, d3=jitter) from $7C
    a.emit(0x0C40, 190)                 # cmpi.w #190, d0
    a.blt("mgc_chk10")
    a.move_w_imm_d(86, 0)               # Lv11 MAX (128x128: meta 86/87)
    a.move_w_imm_d(52, 1)
    a.move_w_imm_d(60, 2)
    a.move_w_imm_d(2, 3)
    a.bra("mgc_pulse_ov")

    a.label("mgc_chk10")
    a.emit(0x0C40, 155)                 # cmpi.w #155, d0
    a.blt("mgc_chk9")
    a.move_w_imm_d(84, 0)               # Lv10 (96x96: meta 84/85)
    a.move_w_imm_d(44, 1)
    a.move_w_imm_d(54, 2)
    a.move_w_imm_d(2, 3)
    a.bra("mgc_pulse_ov")

    a.label("mgc_chk9")
    a.emit(0x0C40, 125)                 # cmpi.w #125, d0
    a.blt("mgc_vanilla")
    a.move_w_imm_d(82, 0)               # Lv9 (80x80: meta 82/83)
    a.move_w_imm_d(36, 1)
    a.move_w_imm_d(48, 2)
    a.move_w_imm_d(1, 3)

    a.label("mgc_pulse_ov")
    a.btst_b_a5(1, 0x4F)                # alternate frame every 2 ticks
    a.beq("mgc_set_pos")
    a.emit_hex("52 40")                 # addq.w #1, d0
    a.bra("mgc_set_pos")

    a.label("mgc_vanilla")
    a.emit_hex("E8 48")                 # lsr.w #4, d0 (0..7)
    a.emit(0x0C40, 7)
    a.ble("mgc_vok")
    a.move_w_imm_d(7, 0)
    a.label("mgc_vok")
    a.emit(0x0640, 14)                  # meta 14..21 (Lv1..Lv8)
    a.move_w_imm_d(28, 1)
    a.move_w_imm_d(42, 2)
    a.move_w_imm_d(0, 3)

    a.label("mgc_set_pos")
    a.emit_hex("D0 40")                 # add.w d0, d0
    a.emit_hex("3B 40 00 3C")           # move.w d0, $3C(a5)
    a.emit_hex("2B 69 00 40 00 40")     # move.l $40(a1), $40(a5)
    a.emit_hex("2B 69 00 44 00 44")     # move.l $44(a1), $44(a5)
    a.emit_hex("95 6D 00 44")           # sub.w d2, $44(a5)
    a.emit_hex("4A 29 00 61")           # tst.b $61(a1)
    a.bne("mgc_left")
    a.emit_hex("D3 6D 00 40")           # add.w d1, $40(a5)
    a.bra("mgc_jit")
    a.label("mgc_left")
    a.emit_hex("93 6D 00 40")           # sub.w d1, $40(a5)
    a.label("mgc_jit")
    a.emit_hex("4A 43")                 # tst.w d3
    a.beq("mgc_draw")
    a.btst_b_a5(0, 0x4F)
    a.beq("mgc_jpos")
    a.emit_hex("44 43")                 # neg.w d3
    a.label("mgc_jpos")
    a.emit_hex("3B 43 00 54")           # move.w d3, $54(a5)

    a.label("mgc_draw")
    a.jsr_abs(FN_CHECK_COLLIDE)         # 0x0156F0 screen coords
    a.jmp_abs(FN_OBJ_RENDER_RET)        # 0x001580 draw (no attack box!)

    a.label("mgc_kill")
    a.jmp_abs(FN_OBJ_DESTROY)

    # =========================================================================
    # B. Helper: mgr_find_closest_enemy -> a2 (active opposing fighter on same lane, or 0)
    # =========================================================================
    a.label("mgr_find_closest_enemy")
    a.movem_save(0x7000)                # save d1-d3
    a.movea_l_imm(2, 0)                 # best a2 = 0
    a.move_w_imm_d(0x7FFF, 3)           # best |dx| = 32767
    a.movea_l_imm(0, 0x00FF8400)
    a.emit_hex("72 03")                 # moveq #3, d1
    a.label("mfce_loop")
    a.emit_hex("4A 68 00 04")           # tst.w $4(a0)
    a.beq("mfce_next")
    a.emit_hex("14 2D 00 6E")           # move.b $6E(a5), d2
    a.emit_hex("B4 28 00 6E")           # cmp.b $6E(a0), d2
    a.beq("mfce_next")
    a.emit_hex("34 2D 00 9C")           # move.w $9C(a5), d2
    a.emit_hex("B4 68 00 9C")           # cmp.w $9C(a0), d2
    a.bne("mfce_next")
    a.emit_hex("4A 68 00 78")           # tst.w $78(a0)
    a.bmi("mfce_next")
    a.emit_hex("34 28 00 40")           # move.w $40(a0), d2
    a.emit_hex("94 6D 00 40")           # sub.w $40(a5), d2
    a.bge("mfce_abs")
    a.emit_hex("44 42")                 # neg.w d2
    a.label("mfce_abs")
    a.emit_hex("B4 43")                 # cmp.w d3, d2
    a.bge("mfce_next")
    a.emit_hex("36 02")                 # move.w d2, d3
    a.emit_hex("24 48")                 # movea.l a0, a2
    a.label("mfce_next")
    a.emit_hex("D1 FC 00 00 04 00")     # adda.l #$400, a0
    a._branch(0x51C9, "mfce_loop")      # dbra d1, mfce_loop
    a.movem_rest(0x000E)                # restore d1-d3
    a.rts()

    # =========================================================================
    # C. sub_obj_mega_reigun (Slot 1 +$100: Colossal Overcharge Giant Spirit Gun)
    # =========================================================================
    a.label("sub_obj_mega_reigun")
    a.emit_hex("4A 38 F5 50")           # tst.b $f550.w
    a.bmi("mgr_draw_only")
    a.emit_hex("4A 38 F5 5A")           # tst.b $f55a.w
    a.bne("mgr_draw_only")

    a.clr_b_a5(0x69)                    # immune to clash hitstop freeze!
    a.clr_b_a5(0x6A)
    a.jsr_abs(FN_FX_ANIM_TICK)
    a.cmpi_b_a5(1, 0x60)
    a.bne("mgr_anim_ok")
    a.clr_b_a5(0x60)
    a.clr_b_a5(0x59)
    a.label("mgr_anim_ok")

    # Periodic ground shockwave dust beneath the giant sphere (every 16f — strictly <= 320px/scanline VDP safe!)
    a.emit_hex("52 2D 00 4F")           # addq.b #1, $4F(a5)
    a.emit_hex("10 2D 00 4F 02 00 00 0F")
    a.bne("mgr_no_dust")
    a.emit_hex("4A AD 00 94")           # skip extra ground dust while locked in Toguro struggle (already has aura!)
    a.beq("mgr_no_dust")
    a.movem_save(0xFFFE)
    a.jsr_abs(FN_FX_GROUND_DUST)
    a.movem_rest(0x7FFF)
    a.label("mgr_no_dust")

    # --- PRIORITY 1: Younger Toguro 100% Ultimate (State 0x49) Hard-Tank Beam Struggle! ---
    a.btst_b_a5(5, 0x4A)                # bit 5 = toguro_beam_clash enabled
    a.beq("mgr_normal_flow")

    a.movea_l_imm(2, 0x00FF8400)
    a.emit_hex("7E 03")                 # moveq #3, d7
    a.label("mgr_tog_scan")
    a.emit_hex("4A 6A 00 04")           # tst.w $4(a2)
    a.beq("mgr_tog_next")
    a.emit_hex("10 2D 00 6E")           # move.b $6E(a5), d0
    a.emit_hex("B0 2A 00 6E")           # cmp.b $6E(a2), d0
    a.beq("mgr_tog_next")
    a.emit_hex("30 2D 00 9C")           # move.w $9C(a5), d0
    a.emit_hex("B0 6A 00 9C")           # cmp.w $9C(a2), d0
    a.bne("mgr_tog_next")
    a.emit_hex("4A 6A 00 78")           # tst.w $78(a2)
    a.bmi("mgr_tog_next")
    a.emit_hex("0C 2A 00 49 00 5D")     # cmpi.b #$49, $5D(a2) (Younger Toguro 100% Super!)
    a.bne("mgr_tog_next")
    a.emit_hex("0C 2A 00 02 00 59")     # cmpi.b #2, $59(a2) (muscles flexed / bracing!)
    a.blt("mgr_tog_next")

    # Signed forward dx = enemy.X - beam.X
    a.emit_hex("30 2A 00 40")           # move.w $40(a2), d0
    a.emit_hex("90 6D 00 40")           # sub.w $40(a5), d0
    a.cmpi_b_a5(0, 0x61)
    a.beq("mgr_tog_dxok")
    a.emit_hex("44 40")                 # neg.w d0
    a.label("mgr_tog_dxok")
    a.emit(0x0C40, 0xFFD0)              # cmpi.w #-48, d0
    a.blt("mgr_tog_next")
    a.emit(0x0C40, 0x0054)              # cmpi.w #84, d0
    a.bgt("mgr_tog_next")

    # *** TOGURO HARD-TANK BEAM STRUGGLE ENGAGED! ***
    a.clr_b_a5(0x89)                    # never destroyed by HB#135 clash!
    a.emit_hex("42 2A 00 69")           # clr.b $69(a2) (smooth live struggle, no 28f freeze!)
    a.clr_l_a5(0x94)                    # suppress redundant clash hitstop while locked

    # Keep Toguro's 100% straining brace animation looping (kf 4..24) until HP hits 0 or beam ends!
    a.emit_hex("0C 2A 00 18 00 59")     # cmpi.b #24, $59(a2)
    a.blt("mgr_tog_kfok")
    a.emit_hex("15 7C 00 04 00 59")     # move.b #4, $59(a2)
    a.emit_hex("42 2A 00 5B")           # clr.b $5B(a2)
    a.emit_hex("42 2A 00 60")           # clr.b $60(a2)
    a.label("mgr_tog_kfok")

    # Tug-of-war pushback: Toguro charges 4.0 px/f forward; beam counter-pushes 4.625 px/f -> net 0.625 px/f agonizing pushback!
    a.move_l_imm_d(0x0004A000, 0)
    a.cmpi_b_a5(0, 0x61)
    a.bne("mgr_tog_push_l")
    a.emit_hex("D1 AA 00 40")           # add.l d0, $40(a2) (push right)
    a.emit_hex("30 38 A0 12 04 40 00 16")  # d0 = right_edge - 22
    a.emit_hex("B0 6A 00 40")           # cmp.w $40(a2), d0
    a.bge("mgr_tog_lock")
    a.emit_hex("35 40 00 40 42 6A 00 42")
    a.bra("mgr_tog_lock")
    a.label("mgr_tog_push_l")
    a.emit_hex("91 AA 00 40")           # sub.l d0, $40(a2) (push left)
    a.emit_hex("30 38 A0 10 06 40 00 16")  # d0 = left_edge + 22
    a.emit_hex("B0 6A 00 40")
    a.ble("mgr_tog_lock")
    a.emit_hex("35 40 00 40 42 6A 00 42")

    # Lock Giant Spirit Gun flush against Toguro's bracing arms/chest (44/51/58px standoff so Toguro stays clearly visible!)
    a.label("mgr_tog_lock")
    a.emit_hex("72 00 12 2D 00 4A 02 01 00 03")  # d1 = tier (0..2)
    a.emit_hex("C2 FC 00 07")           # mulu.w #7, d1 -> 0 / 7 / 14
    a.emit(0x0641, 44)                  # lock_off = 44 / 51 / 58
    a.emit_hex("30 2A 00 40")           # d0 = toguro.X
    a.cmpi_b_a5(0, 0x61)
    a.bne("mgr_tog_ll")
    a.emit_hex("90 41")                 # sub.w d1, d0
    a.bra("mgr_tog_lset")
    a.label("mgr_tog_ll")
    a.emit_hex("D0 41")                 # add.w d1, d0
    a.label("mgr_tog_lset")
    a.emit_hex("3B 40 00 40")           # move.w d0, $40(a5)
    a.clr_w_a5(0x42)

    a.move_w_imm_d(3, 0)
    a.btst_b_a5(0, 0x4F)
    a.beq("mgr_tog_jit")
    a.emit_hex("44 40")                 # neg.w d0
    a.label("mgr_tog_jit")
    a.emit_hex("3B 40 00 54")           # beam X jitter +-3
    a.emit_hex("44 40")
    a.emit_hex("35 40 00 54")           # Toguro counter-jitter -+3
    a.emit_hex("31 FC 00 04 F5 68")     # screen shake timer = 4
    a.emit_hex("31 FC 01 00 F5 6A")     # screen shake amp = 0x100

    # Struggle damage & sparks every 3 frames
    a.emit_hex("53 2D 00 4E")           # subq.b #1, $4E(a5)
    a.bgt("mgr_draw_full")
    a.move_b_imm_a5(3, 0x4E)            # reset 3-frame struggle tick

    # Spawn clash spark throttled (1 every 12f = lcm(3,4), strictly <= 320px/scanline VDP safe!) + clash SFX
    a.emit_hex("10 2D 00 4F 02 00 00 03")
    a.bne("mgr_tog_nospk")
    a.movem_save(0xFFFE)
    a.emit_hex("3A 2D 00 40")           # move.w $40(a5), d5
    a.emit_hex("DA 6A 00 40")           # add.w $40(a2), d5
    a.emit_hex("E2 45")                 # asr.w #1, d5 (midpoint X)
    a.emit_hex("3C 2A 00 44")           # move.w $44(a2), d6
    a.emit(0x0446, 36)                  # subi.w #36, d6 (torso Y)
    a.jsr_abs(FN_FX_HIT_SPARK)
    a.movem_rest(0x7FFF)
    a.label("mgr_tog_nospk")
    a.emit_hex("11 FC 00 77 A0 30")     # clash SFX $77

    # Drain Toguro's HP: Lv9=4, Lv10=5, Lv11=6 per 3f tick!
    a.emit_hex("70 00 10 2D 00 4A 02 00 00 03")  # d0 = tier (0..2)
    a.emit_hex("58 40")                 # addq.w #4, d0 -> 4 / 5 / 6
    a.emit_hex("91 6A 00 78")           # sub.w d0, $78(a2)
    a.emit_hex("4A 6A 00 78")           # tst.w $78(a2)
    a.ble("mgr_force_ko")               # HP <= 0 -> ANIME CLIMAX KO!!

    a.emit_hex("53 6D 00 48")           # subq.w #1, $48(a5) (beam energy)
    a.ble("mgr_explode")
    a.bra("mgr_draw_full")

    a.label("mgr_tog_next")
    a.emit_hex("D5 FC 00 00 04 00")     # adda.l #$400, a2
    a._branch(0x51CF, "mgr_tog_scan")   # dbra d7, mgr_tog_scan

    # --- PRIORITY 2: Guard-Grind Continuous Pushback OR Clean Impact! ---
    a.label("mgr_normal_flow")
    # Tick grind cooldown ($4B): counts 6 -> 5 -> ... -> 1 (re-arms $94 at 1 while staying in grind mode!) -> 0
    a.emit_hex("4A 2D 00 4B")           # tst.b $4B(a5)
    a.beq("mgr_chk_hit")
    a.emit_hex("53 2D 00 4B")           # subq.b #1, $4B(a5)
    a.cmpi_b_a5(1, 0x4B)                # cmpi.b #1, $4B(a5)
    a.bne("mgr_chk_hit")
    a.move_l_imm_a5(0xFFFFFFFF, 0x94)   # re-arm multi-hit guard grind without dropping grind speed!

    a.label("mgr_chk_hit")
    a.btst_b_a5(3, 0x89)                # did 0x01F21E hit/guard a defender?
    a.beq("mgr_post_hit")
    a.clr_b_a5(0x89)

    a.bsr("mgr_find_closest_enemy")
    a.emit_hex("20 0A")                 # move.l a2, d0
    a.beq("mgr_explode")

    # Is defender GUARDING (State 0x04) AND guard_grind enabled (bit 4 of $4A)?
    a.btst_b_a5(4, 0x4A)
    a.beq("mgr_clean_hit")
    a.emit_hex("0C 2A 00 04 00 5D")     # cmpi.b #4, $5D(a2) (State 0x04 = Guard!)
    a.bne("mgr_clean_hit")

    # *** GUARD-GRIND CONTINUOUS PUSHBACK (DOES NOT EXPLODE!) ***
    a.emit_hex("4A 6A 00 78")           # tst.w $78(a2) (guard chip reached 0 HP?)
    a.ble("mgr_force_ko")               # Chip-KO breakthrough!
    a.emit_hex("53 6D 00 48")           # subq.w #1, $48(a5) (beam grind energy)
    a.ble("mgr_explode")

    a.move_b_imm_a5(6, 0x4B)            # next guard chip tick in 5 frames (re-arms at 1, cruises at 0)
    # Cap defender excessive guard slide ($10(a2)) to 1.75 px/f so they stay pinned to the beam!
    a.move_l_imm_d(0x0001C000, 0)
    a.emit_hex("B0 AA 00 10")           # cmp.l $10(a2), d0 (d0 - $10(a2))
    a.bge("mgr_gspd_ok")
    a.emit_hex("25 40 00 10")           # move.l d0, $10(a2)
    a.label("mgr_gspd_ok")
    # Slow beam to heavy grinding push speed +-1.5 px/f
    a.move_l_imm_d(0x00018000, 0)
    a.cmpi_b_a5(0, 0x61)
    a.beq("mgr_gv_set")
    a.emit_hex("44 80")                 # neg.l d0
    a.label("mgr_gv_set")
    a.emit_hex("2B 40 00 10")           # move.l d0, $10(a5)
    a.emit_hex("31 FC 00 03 F5 68")     # shake timer = 3
    a.emit_hex("31 FC 00 80 F5 6A")     # shake amp = 0x80
    a.bra("mgr_post_hit")

    # *** CLEAN UNBLOCKED HIT: Massive tier bonus damage + Mega Detonation! ***
    a.label("mgr_clean_hit")
    a.emit_hex("70 00 10 2D 00 4A 02 00 00 03")  # tier (0..2)
    a.emit_hex("0C 40 00 00")
    a.bne("mgr_ch_t1")
    a.move_w_imm_d(48, 0)               # Lv9 bonus +48 (total 64)
    a.bra("mgr_ch_app")
    a.label("mgr_ch_t1")
    a.emit_hex("0C 40 00 01")
    a.bne("mgr_ch_t2")
    a.move_w_imm_d(72, 0)               # Lv10 bonus +72 (total 92)
    a.bra("mgr_ch_app")
    a.label("mgr_ch_t2")
    a.move_w_imm_d(104, 0)              # Lv11 MAX bonus +104 (total 128!)
    a.label("mgr_ch_app")
    a.emit_hex("91 6A 00 78")           # sub.w d0, $78(a2)
    a.emit_hex("4A 6A 00 78")           # tst.w $78(a2)
    a.blt("mgr_force_ko")
    a.bra("mgr_explode")

    # Mid-grind smoothing & corner-pin handling
    a.label("mgr_post_hit")
    a.clr_b_a5(0x89)                    # ignore weak projectile clashes
    a.emit_hex("4A 2D 00 4B")           # currently grinding?
    a.beq("mgr_cruise")

    # Mid-grind: keep capping guarding enemy slide & pin beam if enemy is against corner wall!
    a.bsr("mgr_find_closest_enemy")
    a.emit_hex("20 0A")
    a.beq("mgr_advance")
    a.emit_hex("0C 2A 00 04 00 5D")     # still guarding?
    a.bne("mgr_cruise")
    a.move_l_imm_d(0x0001C000, 0)
    a.emit_hex("B0 AA 00 10")
    a.bge("mgr_mg_jit")
    a.emit_hex("25 40 00 10")
    a.label("mgr_mg_jit")
    a.move_w_imm_d(2, 0)
    a.btst_b_a5(0, 0x4F)
    a.beq("mgr_mg_jset")
    a.emit_hex("44 40")
    a.label("mgr_mg_jset")
    a.emit_hex("3B 40 00 54")           # vibrate +-2 px during grind!
    # Guard standoff clamp: keep beam leading edge locked 38px in front of guarding defender (both midscreen & corner!)
    a.cmpi_b_a5(0, 0x61)
    a.bne("mgr_pin_l")
    a.emit_hex("30 2A 00 40 04 40 00 26")  # d0 = enemy.X - 38
    a.emit_hex("B0 6D 00 40")           # cmp.w beam.X, (enemy.X - 38)
    a.bgt("mgr_advance")                # beam.X < enemy.X - 38 -> advance right!
    a.bra("mgr_draw_full")              # hold flush against guarding defender!
    a.label("mgr_pin_l")
    a.emit_hex("30 2A 00 40 06 40 00 26")  # d0 = enemy.X + 38
    a.emit_hex("B0 6D 00 40")           # cmp.w beam.X, (enemy.X + 38)
    a.blt("mgr_advance")                # beam.X > enemy.X + 38 -> advance left!
    a.bra("mgr_draw_full")

    a.label("mgr_cruise")
    a.emit_hex("2B 6D 00 4C 00 10")     # restore full cruise speed $10(a5) = $4C(a5)
    a.emit_hex("4A AD 00 94")           # if $94 was cleared by Toguro disengage, restore it!
    a.bne("mgr_advance")
    a.move_l_imm_a5(0xFFFFFFFF, 0x94)

    a.label("mgr_advance")
    a.emit_hex("20 2D 00 10 D1 AD 00 40")  # add.l $10(a5), $40(a5)
    # Offscreen check with generous +-64px margin for 128px sphere
    a.emit_hex("30 2D 00 40")
    a.emit_hex("32 38 A0 12")
    a.emit(0x0641, 0x0040)
    a.emit_hex("B0 41")
    a.bgt("mgr_kill")
    a.emit_hex("32 38 A0 10")
    a.emit(0x0441, 0x0040)
    a.emit_hex("B0 41")
    a.blt("mgr_kill")

    a.label("mgr_draw_full")
    a.jsr_abs(FN_DRAW_SPRITE)
    a.jsr_abs(FN_CHECK_COLLIDE)
    a.jmp_abs(FN_OBJ_RENDER_RET)

    a.label("mgr_draw_only")
    a.jsr_abs(FN_CHECK_COLLIDE)
    a.jmp_abs(FN_OBJ_RENDER_RET)

    # Shared authentic slow-mo KO transition for a2 (Toguro Beam Struggle KO / Guard Chip-KO / Clean KO!)
    a.label("mgr_force_ko")
    a.emit_hex("35 7C FF FF 00 78")     # move.w #-1, $78(a2) (authentic KO sentinel)
    a.movem_save(0xFFFE)
    a.emit_hex("28 4A")                 # movea.l a2, a4
    a.jsr_abs(FN_FIGHTER_KO_SFX)        # 0x01FA70: fighter KO scream + $F558=0xA0 slow-mo!
    a.movem_rest(0x7FFF)
    a.emit_hex("15 7C 00 05 00 5D")     # $5D(a2) = State 0x05 (Knockback launch)
    a.emit_hex("15 7C 00 25 00 5F")     # $5F(a2) = Anim 0x25 (KO blowback)
    a.emit_hex("25 7C 00 00 38 00 00 4C")  # gravity
    a.emit_hex("25 7C FF FA 00 00 00 14")  # upward launch vy = -6.0
    a.move_l_imm_d(0x00024000, 0)       # blow away from beam at +-2.25 px/f
    a.cmpi_b_a5(0, 0x61)
    a.beq("mgr_ko_vx")
    a.emit_hex("44 80")
    a.label("mgr_ko_vx")
    a.emit_hex("25 40 00 10")           # $10(a2) = launch vx
    a.emit_hex("42 2A 00 59")           # $59 = 0
    a.emit_hex("15 7C 00 08 00 5A")     # $5A = 8
    a.emit_hex("15 7C 00 FF 00 5B")     # $5B = 0xFF
    a.emit_hex("42 2A 00 60")           # $60 = 0
    a.emit_hex("42 2A 00 64")           # $64 = 0
    a.emit_hex("42 2A 00 77")           # $77 = 0
    a.emit_hex("15 7C 00 20 00 6C")     # $6C = 0x20
    a.emit_hex("15 7C 00 20 00 6D")     # $6D = 0x20

    a.label("mgr_explode")
    a.movem_save(0xFFFE)
    a.emit_hex("3A 2D 00 40")           # d5 = beam X
    a.emit_hex("3C 2D 00 44")           # d6 = beam Y
    a.jsr_abs(FN_FX_MEGA_BLAST)         # 0x01FE36 massive Spirit Gun explosion!
    a.movem_rest(0x7FFF)

    a.label("mgr_kill")
    a.jmp_abs(FN_OBJ_DESTROY)

    # =========================================================================
    # D. Helper: forge_spawn_rom_bolt (d0=(vhi<<16)|slot, d2=dx, d3=dy, d4=vx_abs, d6_lo=rom_anim, d7=cram_bits)
    # =========================================================================
    a.label("forge_spawn_rom_bolt")
    a.movem_save(0xFFE0)                # save d0-d7, a0-a2
    a.move_l_lbl_to_d("sub_obj_forge_bolt", 1)
    # Compute world X = caster.X +- dx, flip vx if facing left
    a.emit_hex("3A 02")                 # move.w d2, d5 (save dx in d5.w)
    a.emit_hex("34 2D 00 40")           # d2 = caster.X
    a.cmpi_b_a5(0, 0x61)
    a.beq("fsrb_r")
    a.emit_hex("94 45")                 # sub.w d5, d2
    a.emit_hex("44 84")                 # neg.l d4 (flip vx)
    a.bra("fsrb_y")
    a.label("fsrb_r")
    a.emit_hex("D4 45")                 # add.w d5, d2
    a.label("fsrb_y")
    a.emit_hex("3A 03")                 # d5.w = dy (negative = up)
    a.emit_hex("36 2D 00 9C")           # d3 = ground Y
    a.emit_hex("D6 45")                 # add.w d5, d3
    a.emit_hex("7A 00")                 # vy = 0
    # d6 = (facing << 8) | (d6 & 0xFF)
    a.emit_hex("02 46 00 FF")
    a.emit_hex("3F 06")                 # move.w d6, -(sp)
    a.emit_hex("7C 00 1C 2D 00 61 E1 4E")  # d6 = facing << 8
    a.emit_hex("8C 5F")                 # or.w (sp)+, d6
    a.emit_hex("3F 07")                 # save cram_bits on stack
    a.emit_hex("7E 00")                 # d7 = 0
    a.bsr("spawn_mod_obj")              # returns a1
    a.move_l_imm_a1(ROM_NATIVE_FX_META, 0x1C)
    a.move_l_imm_a1(ROM_NATIVE_FX_BANK, 0x20)
    a.move_l_imm_a1(ROM_NATIVE_FX_ANIM, 0x50)
    a.move_l_imm_a1(ROM_NATIVE_FX_HBOX, 0x8C)
    a.emit_hex("30 1F")                 # move.w (sp)+, d0 (cram_bits)
    a.emit(0x0269, 0x9FFF, 0x0024)      # andi.w #$9FFF, $24(a1)
    a.emit_hex("81 69 00 24")           # or.w d0, $24(a1)
    a.movem_rest(0x07FF)
    a.rts()

    # =========================================================================
    # E. forge_overcharge_tick: main caster controller (d2=sp_drain, d3=cram_bits, d4=flags, d5=max_ticks)
    # =========================================================================
    a.label("forge_overcharge_tick")
    a.movem_save(0xFFE0)                # save d0-d7, a0-a2

    # 1. On kf==0 && tick==0: init $7C=0 & capture button mode (A=fast, B=normal, C=toggle-charge)
    a.cmpi_b_a5(0, 0x59)
    a.bne("foc_not_kf0")
    a.cmpi_b_a5(0, 0x5B)
    a.bne("foc_done")
    a.clr_w_a5(0x7C)
    a.emit_hex("10 2D 00 71 80 2D 00 73")  # d0 = $71 | $73 (held or pressed)
    a.emit_hex("08 00 00 06")           # btst #6, d0 (A button?)
    a.beq("foc_chk_b")
    a.emit(0x08ED, 0x0001, 0x004D)      # bset #1, $4D(a5) (fast_shot = 1)
    a.bra("foc_done")
    a.label("foc_chk_b")
    a.emit_hex("08 00 00 04")           # btst #4, d0 (B button?)
    a.bne("foc_done")
    a.emit_hex("08 00 00 05")           # btst #5, d0 (C button?)
    a.beq("foc_done")
    a.emit(0x08ED, 0x0000, 0x004D)      # bset #0, $4D(a5) (mode_c = 1)
    a.bra("foc_done")

    a.label("foc_not_kf0")
    # 2. If kf == 4 and not yet fired (bit 2 of $4D == 0): CHARGE STANCE!
    a.cmpi_b_a5(4, 0x59)
    a.bne("foc_chk_triple")
    a.btst_b_a5(2, 0x4D)
    a.bne("foc_done")

    # Keep kf 4 pinned!
    a.clr_b_a5(0x5B)

    # Check Cancel: Back pressed (dir bit 2 if facing right, bit 3 if facing left) OR C pressed in A/B mode
    a.btst_b_a5(0, 0x4D)
    a.bne("foc_chk_c_can")
    a.btst_b_a5(5, 0x72)                # C newly pressed cancels A/B charge
    a.bne("foc_cancel")
    a.bra("foc_chk_back")
    a.label("foc_chk_c_can")
    a.cmpi_b_a5(4, 0x4E)                # after 4 frames in C-mode, pressing C again cancels
    a.blt("foc_chk_back")
    a.btst_b_a5(5, 0x72)
    a.bne("foc_cancel")
    a.label("foc_chk_back")
    a.cmpi_b_a5(0, 0x61)
    a.beq("foc_bk_r")
    a.btst_b_a5(3, 0x72)                # facing left -> Right pressed = cancel
    a.bne("foc_cancel")
    a.bra("foc_chk_rel")
    a.label("foc_bk_r")
    a.btst_b_a5(2, 0x72)                # facing right -> Left pressed = cancel
    a.bne("foc_cancel")

    # Check Release / Fire trigger!
    a.label("foc_chk_rel")
    a.btst_b_a5(0, 0x4D)                # mode_c?
    a.bne("foc_rel_cmode")
    a.emit_hex("10 2D 00 71 02 00 00 50")  # A or B still held?
    a.beq("foc_fire")                   # Released -> FIRE!
    a.bra("foc_do_charge")
    a.label("foc_rel_cmode")
    a.emit_hex("10 2D 00 72 02 00 00 50")  # A or B newly pressed?
    a.beq("foc_do_charge")
    a.btst_b_a5(6, 0x72)                # A pressed -> fast_shot
    a.beq("foc_fire")
    a.emit(0x08ED, 0x0001, 0x004D)
    a.bra("foc_fire")

    # Still charging! Ensure hand charge orb (+$200) is spawned
    a.label("foc_do_charge")
    a.emit_hex("22 4D D3 FC 00 00 02 00")  # a1 = a5 + $200
    a.emit_hex("4A 69 00 04")           # tst.w $4(a1)
    a.bne("foc_orb_ok")
    a.movem_save(0xFFE0)
    a.emit_hex("3F 03")                 # push cram_bits BEFORE overwriting d3 with caster.Y!
    a.move_l_imm_d(0x00400200, 0)       # Slot 2 +$200, full vhi=0x0040 (up to 64 tiles!)
    a.move_l_lbl_to_d("sub_obj_mega_charge", 1)
    a.emit_hex("34 2D 00 40 36 2D 00 44")
    a.emit_hex("78 00 7A 00")           # vx=0, vy=0
    a.emit_hex("7C 00 1C 2D 00 61 E1 4E")  # facing << 8
    a.emit_hex("7E 00")
    a.bsr("spawn_mod_obj")
    a.emit_hex("30 1F")                 # pop cram_bits -> d0
    a.emit(0x0269, 0x9FFF, 0x0024)
    a.emit_hex("81 69 00 24")           # or.w d0, $24(a1)
    a.movem_rest(0x07FF)
    a.label("foc_orb_ok")

    # Increment charge elapsed counter ($4E)
    a.cmpi_b_a5(0xFF, 0x4E)
    a.beq("foc_sp_chk")
    a.emit_hex("52 2D 00 4E")           # addq.b #1, $4E(a5)

    # Drain SP continuously from Full (223) all the way to Empty (0)!
    a.label("foc_sp_chk")
    a.emit_hex("30 2D 00 B8")           # d0 = $B8(a5) (SP)
    a.beq("foc_chg_sfx")                # SP == 0 -> hold max charged orb!
    a.emit_hex("B0 42")                 # cmp.w d2, d0 (SP vs sp_drain)
    a.bge("foc_sp_full")
    a.emit_hex("32 00")                 # d1 = remaining SP (< sp_drain)
    a.bra("foc_sp_sub")
    a.label("foc_sp_full")
    a.emit_hex("32 02")                 # d1 = sp_drain
    a.label("foc_sp_sub")
    a.emit_hex("93 6D 00 B8")           # sub.w d1, $B8(a5)
    a.emit_hex("D3 6D 00 7C")           # add.w d1, $7C(a5)
    a.cmpi_w_a5(223, 0x7C)
    a.ble("foc_chg_sfx")
    a.move_w_imm_a5(223, 0x7C)

    # Charge SFX every 4f + Overcharge ground dust & screen tremble every 8f when $7C >= 125!
    a.label("foc_chg_sfx")
    a.emit_hex("10 2D 00 4F 02 00 00 03")
    a.bne("foc_done")
    a.emit_hex("11 FC 00 A6 A0 30")     # Rei-Gun charge pulse SFX $A6
    a.cmpi_w_a5(125, 0x7C)
    a.blt("foc_done")
    a.emit_hex("10 2D 00 4F 02 00 00 07")
    a.bne("foc_done")
    a.movem_save(0xFFFE)
    a.jsr_abs(FN_FX_GROUND_DUST)        # arena ground shockwave while overcharging!
    a.movem_rest(0x7FFF)
    a.emit_hex("31 FC 00 02 F5 68")
    a.emit_hex("31 FC 00 80 F5 6A")
    a.bra("foc_done")

    # Cancel charge cleanly (use real FN_OBJ_DESTROY on +$200 so all 0x100 bytes zero out cleanly!)
    a.label("foc_cancel")
    a.emit_hex("4A 6D 02 04")           # tst.w $204(a5)
    a.beq("foc_can_no_orb")
    a.movem_save(0xFFFE)
    a.emit_hex("DB FC 00 00 02 00")     # adda.l #$200, a5
    a.jsr_abs(FN_OBJ_DESTROY)           # cleanly zeroes all 0x100 bytes of Slot 2!
    a.movem_rest(0x7FFF)
    a.label("foc_can_no_orb")
    a.clr_w_a5(0x7C)
    a.emit(0x08ED, 0x0002, 0x004D)      # bset #2, $4D(a5) (fired/done)
    a.move_b_imm_a5(8, 0x59)            # jump to recovery kf 8
    a.clr_b_a5(0x5B)
    a.bra("foc_done")

    # =========================================================================
    # FIRE! Destroy hand orb cleanly via FN_OBJ_DESTROY, advance to kf 5, branch: Triple / Mid / Giant!
    # =========================================================================
    a.label("foc_fire")
    a.emit_hex("4A 6D 02 04")           # tst.w $204(a5)
    a.beq("foc_fire_no_orb")
    a.movem_save(0xFFFE)
    a.emit_hex("DB FC 00 00 02 00")     # adda.l #$200, a5
    a.jsr_abs(FN_OBJ_DESTROY)           # cleanly zeroes all 0x100 bytes of Slot 2!
    a.movem_rest(0x7FFF)
    a.label("foc_fire_no_orb")
    a.emit(0x08ED, 0x0002, 0x004D)      # bset #2, $4D(a5) (fired_flag = 1)
    a.move_b_imm_a5(5, 0x59)            # advance to firing kf 5
    a.clr_b_a5(0x5B)

    a.emit_hex("30 2D 00 7C")           # d0 = charge (0..223)
    # Branch A: Overcharged Giant Spirit Gun ($7C >= 125)?
    a.emit(0x0C40, 125)
    a.bge("foc_fire_giant")

    # Branch B: Quick Tap Normal 3-Shot Rei-Gun ($7C <= 12 and triple enabled)?
    a.emit_hex("08 04 00 00")           # btst #0, d4 (triple_normal_shots)
    a.beq("foc_fire_mid")
    a.emit(0x0C40, 12)
    a.bgt("foc_fire_mid")

    # *** NORMAL 3-SHOT REI-GUN: Shot 1 now (Slot 1), Shot 2 @ kf5 t4, Shot 3 @ kf6 t2! ***
    a.emit(0x08ED, 0x0003, 0x004D)      # bset #3, $4D(a5) (triple_mode = 1)
    a.emit_hex("3E 03")                 # d7 = cram_bits (MUST copy BEFORE overwriting d3 with dy!)
    a.move_l_imm_d(0x00400100, 0)       # Slot 1 +$100, vhi=0x0040
    a.move_w_imm_d(30, 2)               # dx = +30
    a.move_w_imm_d(0xFFDA, 3)           # dy = -38
    a.move_l_imm_d(_f1616(7.5), 4)
    a.btst_b_a5(1, 0x4D)                # A (fast) or B (normal)?
    a.bne("foc_s1_spd")
    a.move_l_imm_d(_f1616(6.25), 4)
    a.label("foc_s1_spd")
    a.move_w_imm_d(1, 6)                # ROM FX_ANIM #1 (Rei-Gun Lv2 crisp bolt)
    a.bsr("forge_spawn_rom_bolt")
    a.clr_w_a5(0x7C)
    a.bra("foc_done")

    # *** MID-CHARGED VANILLA REI-GUN (Lv2..Lv8, 13 <= $7C <= 124) ***
    a.label("foc_fire_mid")
    a.emit_hex("E8 48")                 # lsr.w #4, d0 -> 0..7
    a.emit(0x0C40, 7)
    a.ble("foc_mid_ok")
    a.move_w_imm_d(7, 0)
    a.label("foc_mid_ok")
    a.emit_hex("3C 00")                 # d6 = rom_fx_anim (0..7)
    a.emit_hex("3E 03")                 # d7 = cram_bits (MUST copy BEFORE overwriting d3 with dy!)
    a.move_l_imm_d(0x00400100, 0)       # Slot 1
    a.move_w_imm_d(30, 2)               # dx = +30
    a.move_w_imm_d(0xFFDA, 3)           # dy = -38
    a.move_l_imm_d(_f1616(6.25), 4)
    a.btst_b_a5(1, 0x4D)
    a.bne("foc_mid_spd")
    a.move_l_imm_d(_f1616(4.5), 4)
    a.label("foc_mid_spd")
    a.bsr("forge_spawn_rom_bolt")
    a.clr_w_a5(0x7C)
    a.bra("foc_done")

    # *** OVERCHARGED COLOSSAL GIANT REI-GUN (Lv9 80x80 / Lv10 96x96 / Lv11 MAX 128x128!) ***
    a.label("foc_fire_giant")
    # Save feature flags (d4), cram_bits (d3), max_ticks (d5) before spawning!
    # Determine tier: d1 = tier (0/1/2), d6 = fx_anim (89/90/91), d7 = energy, a0_lo = dy
    a.emit(0x0C40, 190)
    a.blt("foc_g_chk10")
    # Tier 2: Lv11 MAX (128x128)
    a.move_w_imm_d(2, 1)                # tier = 2
    a.move_w_imm_d(FX_ANIM_OVERCHARGE_LV11, 6)
    a.emit_hex("3E 05")                 # energy = max_grind_ticks (default 46 -> 276 HP Toguro drain!)
    a.movea_l_imm(0, 58)                # dy_up = 58
    a.bra("foc_g_spawn")

    a.label("foc_g_chk10")
    a.emit(0x0C40, 155)
    a.blt("foc_g_t9")
    # Tier 1: Lv10 (96x96)
    a.move_w_imm_d(1, 1)                # tier = 1
    a.move_w_imm_d(FX_ANIM_OVERCHARGE_LV10, 6)
    a.emit_hex("3E 05")                 # energy = max_ticks * 5 / 8 (~28)
    a.emit_hex("E2 4F")                 # lsr.w #1, d7 (0.5x)
    a.emit(0x0647, 5)                   # + 5 -> ~28
    a.movea_l_imm(0, 52)                # dy_up = 52
    a.bra("foc_g_spawn")

    a.label("foc_g_t9")
    # Tier 0: Lv9 (80x80)
    a.move_w_imm_d(0, 1)                # tier = 0
    a.move_w_imm_d(FX_ANIM_OVERCHARGE_LV9, 6)
    a.emit_hex("3E 05")                 # energy = max_ticks * 3 / 8 (~18)
    a.emit_hex("E4 4F")                 # lsr.w #2, d7 (0.25x)
    a.emit(0x0647, 6)                   # + 6 -> ~17
    a.movea_l_imm(0, 46)                # dy_up = 46

    a.label("foc_g_spawn")
    # Pack $4A(a1) byte = tier | (d4 & 0x30) (guard_grind bit4, toguro_clash bit5) into stack!
    a.emit_hex("02 44 00 30")           # d4 &= 0x30
    a.emit_hex("82 44")                 # or.w d4, d1 -> combined $4A byte!
    a.emit_hex("3F 01")                 # push combined $4A byte
    a.emit_hex("3F 03")                 # push cram_bits
    a.emit_hex("3F 08")                 # push dy_up (move.w a0, -(sp))

    a.move_l_imm_d(0x00400100, 0)       # Slot 1 +$100, full 64-tile VRAM window vhi=0x0040!
    a.move_l_lbl_to_d("sub_obj_mega_reigun", 1)
    a.emit_hex("34 2D 00 40")           # d2 = caster.X
    a.emit_hex("36 2D 00 9C")           # d3 = ground.Y
    a.emit_hex("96 5F")                 # sub.w (sp)+, d3 (Y = ground.Y - dy_up)
    a.move_l_imm_d(_f1616(4.25), 4)     # heavy relentless cruise speed (A = 4.25, B = 3.5)
    a.btst_b_a5(1, 0x4D)
    a.bne("foc_g_dir")
    a.move_l_imm_d(_f1616(3.5), 4)
    a.label("foc_g_dir")
    a.cmpi_b_a5(0, 0x61)
    a.beq("foc_g_r")
    a.emit_hex("44 84")                 # neg.l d4 (facing left)
    a.emit(0x0442, 46)                  # X -= 46
    a.bra("foc_g_go")
    a.label("foc_g_r")
    a.emit(0x0642, 46)                  # X += 46
    a.label("foc_g_go")
    a.emit_hex("7A 00")                 # vy = 0
    a.emit_hex("3F 06")                 # save fx_anim (89/90/91)
    a.emit_hex("7C 00 1C 2D 00 61 E1 4E")  # d6 = facing << 8
    a.emit_hex("8C 5F")                 # d6 |= fx_anim
    a.bsr("spawn_mod_obj")              # spawns a1 with arena FX tables & $48(a1) = d7 (energy)!
    # Configure sub_obj_mega_reigun fields on a1:
    a.emit_hex("23 44 00 4C")           # $4C(a1) = base_vx
    a.emit_hex("30 1F")                 # pop cram_bits
    a.emit(0x0269, 0x9FFF, 0x0024)      # set CRAM Line 2!
    a.emit_hex("81 69 00 24")
    a.emit_hex("30 1F")                 # pop combined $4A flags+tier
    a.emit_hex("13 40 00 4A")           # move.b d0, $4A(a1)
    a.clr_b_a1(0x4B)                    # grind_cd = 0
    a.move_b_imm_a1(1, 0x4E)            # struggle_cd = 1 (first clash tick hits immediately!)
    a.clr_b_a1(0x4F)                    # life_tick = 0
    a.clr_w_a5(0x7C)                    # clear caster charge
    # Launch shockwave dust + flash + screen shake!
    a.movem_save(0xFFFE)
    a.jsr_abs(FN_FX_GROUND_DUST)
    a.emit_hex("3A 29 00 40 3C 29 00 44")
    a.jsr_abs(FN_FX_HIT_SPARK)
    a.movem_rest(0x7FFF)
    a.emit_hex("31 FC 00 0A F5 68")     # launch screen shake = 10f
    a.emit_hex("31 FC 02 00 F5 6A")
    a.bra("foc_done")

    # 3. Staggered Shot 2 (@ kf5, tick 4) & Shot 3 (@ kf6, tick 2) when triple_mode (bit 3 of $4D) is set!
    a.label("foc_chk_triple")
    a.btst_b_a5(3, 0x4D)
    a.beq("foc_done")
    a.cmpi_b_a5(5, 0x59)
    a.bne("foc_chk_s3")
    a.cmpi_b_a5(4, 0x5B)
    a.bne("foc_done")
    # Shot 2: Slot 2 +$200 (vhi=0x0058), upper-mid horizontal stream
    a.emit_hex("3E 03")                 # d7 = cram_bits (BEFORE overwriting d3!)
    a.move_l_imm_d(0x00580200, 0)
    a.move_w_imm_d(26, 2)               # dx = +26
    a.move_w_imm_d(0xFFD0, 3)           # dy = -48
    a.move_l_imm_d(_f1616(7.0), 4)
    a.btst_b_a5(1, 0x4D)
    a.bne("foc_s2_spd")
    a.move_l_imm_d(_f1616(5.75), 4)
    a.label("foc_s2_spd")
    a.move_w_imm_d(1, 6)                # ROM FX_ANIM #1
    a.bsr("forge_spawn_rom_bolt")
    a.bra("foc_done")

    a.label("foc_chk_s3")
    a.cmpi_b_a5(6, 0x59)
    a.bne("foc_done")
    a.cmpi_b_a5(2, 0x5B)
    a.bne("foc_done")
    # Shot 3: Slot 3 +$300 (vhi=0x0070), lower-mid punchier finisher bolt!
    a.emit_hex("3E 03")                 # d7 = cram_bits (BEFORE overwriting d3!)
    a.move_l_imm_d(0x00700300, 0)
    a.move_w_imm_d(26, 2)               # dx = +26
    a.move_w_imm_d(0xFFE6, 3)           # dy = -26
    a.move_l_imm_d(_f1616(6.5), 4)
    a.btst_b_a5(1, 0x4D)
    a.bne("foc_s3_spd")
    a.move_l_imm_d(_f1616(5.25), 4)
    a.label("foc_s3_spd")
    a.move_w_imm_d(2, 6)                # ROM FX_ANIM #2 (slightly bigger 3rd shot!)
    a.bsr("forge_spawn_rom_bolt")

    a.label("foc_done")
    a.movem_rest(0x07FF)
    a.rts()


def emit_nine_dragons_helpers(a: Any) -> None:
    """Emit 68000 runtime helpers for `nine_dragons_barrage` (~1.2KB total, strictly zero DMA overflow):
      - `forge_nine_dragons_tick`: Caster state-frame controller (consumes Phase-2 SUB_12 @ kf0,
          spawns `sub_obj_nine_dragons_ctrl` in a5+$100 @ kf1, restores normal physics @ kf3).
      - `sub_obj_nine_dragons_ctrl`: Master coordinator in a5+$100; resets per-frame DMA flag `$4A`
          before dynamic-pool dragons run, steps PRNG, and spawns 3..9 full-bodied homing Black Dragons
          into Treasure's 16-slot global dynamic pool (`$FF9400..$FF9BFF`, via `FN_DYN_POOL_ALLOC`).
      - `sub_obj_homing_dragon`: Individual 0x80-byte Black Dragon (Head M38 + 6 flowing 8-angle
          Body Scale segments M43/M44/M45 = ~105px serpentine tail using Treasure's `$27` NO-DMA flag
          with split Head/Body per-frame DMA bits -> constant 51 tiles/frame for all 9 dragons combined!).
          Unfurls smoothly from Hiei's palm, flies in Stage-1 randomized chaotic sine curves before Stage-2
          16-sector homing lock onto the opposing fighter, with authentic guard chip, blowback juggle,
          black-flame explosions, and slow-mo KO!
    """
    # =========================================================================
    # A. forge_nine_dragons_tick
    #    Inputs: d2=(stagger<<8)|count, d3=(chip<<8)|dmg, d4=(consume_p2<<8)|cram_line
    # =========================================================================
    a.label("forge_nine_dragons_tick")
    a.movem_save(0xFFE0)                # save d0-d7, a0-a2

    # --- 1. kf==0 && tick==0: consume Phase-2 SUB_12 cleanly (once per transformation!) ---
    a.cmpi_b_a5(0, 0x59)
    a.bne("nd_chk_kf1")
    a.cmpi_b_a5(0, 0x5B)
    a.bne("nd_tick_done")
    a.emit_hex("30 04 E0 48")           # d0 = consume_p2 (d4 >> 8)
    a.beq("nd_k0_fx")
    a.emit_hex("4A 6D 01 04")           # tst.w $104(a5)
    a.beq("nd_k0_fx")
    a.emit_hex("0C AD 00 01 3F C8 01 00")  # cmpi.l #$00013FC8, $100(a5)
    a.bne("nd_k0_fx")
    # Destroy SUB_12 cleanly via FN_OBJ_DESTROY so Phase-2 cannot re-trigger or exhaust-KO mid-cast!
    a.movem_save(0xFFFE)
    a.emit_hex("DB FC 00 00 01 00")     # a5 += $100
    a.jsr_abs(FN_OBJ_DESTROY)
    a.movem_rest(0x7FFF)
    a.emit(0x08ED, 0x0007, 0x004D)      # bset #7, $4D(a5) (remember to restore physics at end)
    a.emit(0x08ED, 0x0004, 0x0064)      # keep Super Armor during dramatic cast!
    a.label("nd_k0_fx")
    a.movem_save(0xFFFE)
    a.jsr_abs(FN_FX_BLACK_FLAME)
    a.movem_rest(0x7FFF)
    a.emit(0x31FC, 12, 0xF568)          # camera shake 12f
    a.emit(0x31FC, 0x0180, 0xF56A)
    a.bra("nd_tick_done")

    # --- 2. kf==1 && tick==0: spawn sub_obj_nine_dragons_ctrl in a5 + $100! ---
    a.label("nd_chk_kf1")
    a.cmpi_b_a5(1, 0x59)
    a.bne("nd_chk_kf3")
    a.cmpi_b_a5(0, 0x5B)
    a.bne("nd_tick_done")
    # Clear slot +$100 safely if anything lingers
    a.emit_hex("4A 6D 01 04")
    a.beq("nd_s1_free")
    a.movem_save(0xFFFE)
    a.emit_hex("DB FC 00 00 01 00")
    a.jsr_abs(FN_OBJ_DESTROY)
    a.movem_rest(0x7FFF)
    a.label("nd_s1_free")
    a.emit_hex("22 4D D3 FC 00 00 01 00")  # a1 = a5 + $100
    a.move_l_lbl_to_d("sub_obj_nine_dragons_ctrl", 0)
    a.emit_hex("23 40 00 00")           # $00(a1) = sub_obj_nine_dragons_ctrl
    a.move_w_imm_a1(0x0100, 0x04)       # active size = 0x0100
    a.move_w_imm_a1(0x0002, 0x06)
    # Store owner's base VRAM tile offset ($24 & 0x07FF) in $24(a1)
    a.emit_hex("30 2D 00 24")
    a.emit(0x0240, 0x07FF)
    a.emit_hex("33 40 00 24")
    a.emit_hex("13 6D 00 26 00 26")     # depth
    a.emit_hex("33 6D 00 3E 00 3E")     # camera scale
    a.move_w_imm_a1(360, 0x48)          # safety timeout = 360 frames (covers staggered 9-dragon wave)
    a.clr_b_a1(0x4A)                    # per-frame DMA-done flag = 0
    a.move_b_imm_a1(1, 0x4B)            # launch Dragon #0 on very next frame!
    a.emit_hex("13 42 00 4C")           # $4C(a1) = dragon_count
    a.clr_b_a1(0x4D)                    # $4D(a1) = spawned (0)
    a.emit_hex("30 02 E0 48")           # d0 = stagger_frames
    a.emit_hex("13 40 00 4E")           # $4E(a1) = stagger_frames
    a.clr_b_a1(0x4F)                    # $4F(a1) = active_count (0)
    a.emit_hex("13 43 00 50")           # $50(a1) = damage_per_dragon
    a.emit_hex("30 03 E0 48")           # d0 = chip_per_dragon
    a.emit_hex("13 40 00 51")           # $51(a1) = chip_per_dragon
    a.emit_hex("30 04 02 40 00 03")     # cram_line (1..3)
    a.emit_hex("EB 48 E5 48")           # lsl.w #5, d0; lsl.w #2 -> Wait: << 13 = lsl.w #8 + lsl.w #5!
    # Fix exact << 13 cleanly via lookup/shift:
    a.buf = a.buf[:-4]                  # remove placeholder above; emit exact lsl #8 + lsl #5
    a.emit_hex("E1 48 EB 48")           # lsl.w #8, d0; lsl.w #5, d0  (exact << 13!)
    a.emit_hex("33 40 00 52")           # $52(a1) = cram_bits (0x4000 for Line 2)
    # Seed 16-bit PRNG from live frame counter ($F560.w) ^ (caster.X << 3) ^ SP ^ 0x5A37
    a.emit_hex("30 38 F5 60")           # move.w $F560.w, d0
    a.emit_hex("32 2D 00 40 E7 49")     # d1 = caster.X << 3
    a.emit_hex("B3 40")                 # eor.w d1, d0
    a.emit_hex("32 2D 00 B8 B3 40")     # eor.w caster.SP, d0
    a.emit(0x0A40, 0x5A37)              # eori.w #$5A37, d0
    a.emit_hex("33 40 00 54")           # $54(a1) = PRNG seed
    a.emit_hex("13 6D 00 6E 00 6E")     # team
    a.emit_hex("33 6D 00 9C 00 9C")     # lane ground Y
    a.bra("nd_tick_done")

    # --- 3. kf==3 && tick==2: restore normal physics & clear Phase-2 armor cleanly ---
    a.label("nd_chk_kf3")
    a.cmpi_b_a5(3, 0x59)
    a.bne("nd_tick_done")
    a.cmpi_b_a5(2, 0x5B)
    a.bne("nd_tick_done")
    a.btst_b_a5(7, 0x4D)
    a.beq("nd_tick_done")
    a.emit(0x08AD, 0x0004, 0x0064)      # bclr #4, $64(a5) (remove Phase-2 armor)
    a.emit(0x0CAD, 0x0001, 0x5946, 0x0090)  # cmpi.l #HIEI_PHASE2_TBL90, $90(a5)
    a.bne("nd_tick_done")
    a.move_l_imm_a5(HIEI_NORMAL_TBL90, 0x90)  # restore Hiei normal physics table!

    a.label("nd_tick_done")
    a.movem_rest(0x07FF)
    a.rts()

    # =========================================================================
    # B. sub_obj_nine_dragons_ctrl (lives in owner + $100, runs BEFORE $FF9400!)
    # =========================================================================
    a.label("sub_obj_nine_dragons_ctrl")
    a.emit_hex("4A 38 F5 50")           # tst.b $f550.w
    a.bmi("ndc_ret")
    a.emit_hex("4A 38 F5 5A")           # tst.b $f55a.w
    a.bne("ndc_ret")

    # CRITICAL: reset per-frame shared DMA flag BEFORE any $FF9400 dragon runs!
    a.clr_b_a5(0x4A)

    a.emit_hex("53 6D 00 48")           # subq.w #1, $48(a5) (safety timeout)
    a.ble("ndc_kill")

    a.movem_save(0xFFE0)                # save d0-d7, a0-a2
    a.emit_hex("24 4D 95 FC 00 00 01 00")  # a2 = owner fighter (a5 - $100)
    a.emit_hex("4A 6A 00 04")           # owner still active?
    a.beq("ndc_kill_pop")

    # Check if all dragons have been spawned
    a.emit_hex("10 2D 00 4D")           # d0 = spawned
    a.emit_hex("B0 2D 00 4C")           # cmp.b total, spawned
    a.bcs("ndc_try_spawn")              # spawned < total -> keep launching!
    # All spawned: wait until active_count == 0
    a.emit_hex("4A 2D 00 4F")
    a.beq("ndc_kill_pop")
    a.bra("ndc_done")

    a.label("ndc_try_spawn")
    a.emit_hex("53 2D 00 4B")           # subq.b #1, $4B(a5) (stagger timer)
    a.bgt("ndc_done")
    a.emit_hex("1B 6D 00 4E 00 4B")     # reload stagger timer

    # Allocate 0x80-byte dynamic pool slot via FN_DYN_POOL_ALLOC (0x01FAB4)
    a.move_l_lbl_to_d("sub_obj_homing_dragon", 0)
    a.jsr_abs(FN_DYN_POOL_ALLOC)        # returns a0 = slot (or 0), trashes d1
    a.emit_hex("20 08")                 # move.l a0, d0
    a.beq("ndc_done")                   # pool busy -> retry next frame!

    # Zero $08..$7F of newly allocated dynamic slot cleanly (30 longs = 120 bytes)
    a.emit_hex("43 E8 00 08")           # lea $8(a0), a1
    a.emit_hex("72 00 74 1D")           # moveq #0, d1; moveq #29, d2
    a.label("ndc_zloop")
    a.emit_hex("22 C1")                 # move.l d1, (a1)+
    a._branch(0x51CA, "ndc_zloop")      # dbra d2, ndc_zloop

    # Step 16-bit PRNG -> d7.w
    a.emit_hex("30 2D 00 54")           # move.w $54(a5), d0
    a.emit(0xC0FC, 25173)               # mulu.w #25173, d0
    a.emit(0x0640, 13849)               # addi.w #13849, d0
    a.emit_hex("3B 40 00 54")           # save updated PRNG
    a.emit_hex("3E 00")                 # d7.w = rng

    # Populate dragon fields in a0 (keeps $10/$12/$14/$40/$44/$4C/$58/$68 fixed for forge_reflect_scan!):
    # Head VRAM attr ($56) = (base_vram + 0x40) | cram_bits | $A03E.w; Body ($50) = (base_vram + 0x58) | cram_bits | $A03E.w
    a.emit_hex("30 2D 00 24")           # d0 = base_vram
    a.emit(0x0640, 0x0040)
    a.emit_hex("80 6D 00 52")           # or.w cram_bits, d0
    a.emit_hex("80 78 A0 3E")           # or.w $A03E.w, d0 (stage sprite priority!)
    a.emit_hex("31 40 00 56")           # $56(a0) = Head VDP attr
    a.emit_hex("30 2D 00 24")
    a.emit(0x0640, 0x0058)
    a.emit_hex("80 6D 00 52")
    a.emit_hex("80 78 A0 3E")
    a.emit_hex("31 40 00 50")           # $50(a0) = Body VDP attr
    # Depth ($5A) & camera scale ($54) (slightly behind fighters so fighters ALWAYS keep top VDP scanline priority!)
    a.emit_hex("10 2A 00 26 58 00 11 40 00 5A")  # $5A(a0) = owner.$26 + 4
    a.emit_hex("31 6A 00 3E 00 54")     # $54(a0) = owner.$3E (camera scale)
    # Spawn World X/Y at Hiei's blazing hand (owner.X +- 26, owner.Y - 38)
    a.emit_hex("34 2A 00 40")           # d2 = owner.X
    a.emit_hex("4A 2A 00 61")           # facing left?
    a.bne("ndc_sp_l")
    a.emit(0x0642, 26)
    a.bra("ndc_sp_y")
    a.label("ndc_sp_l")
    a.emit(0x0442, 26)
    a.label("ndc_sp_y")
    a.emit_hex("31 42 00 40")           # $40(a0) = X
    a.emit_hex("36 2A 00 44")           # d3 = owner.Y
    a.emit(0x0443, 38)                  # Y - 38
    a.emit_hex("31 43 00 44")           # $44(a0) = Y

    # Launch angle from 9-entry fan table + PRNG jitter (+-32), mirrored if owner faces left!
    a.emit_hex("70 00 10 2D 00 4D")     # d0 = dragon_idx (0..8)
    a.emit_hex("3C 00")                 # save dragon_idx in d6.w
    a.emit_hex("D0 40")                 # word offset
    a.movea_l_lbl(1, "nd_launch_angles")
    a.emit_hex("30 31 00 00")           # move.w (a1, d0.w), d0 (base right-facing angle)
    a.emit_hex("4A 2A 00 61")           # owner facing left?
    a.beq("ndc_ang_jit")
    a.emit_hex("32 00 30 3C 04 00 90 41")  # d0 = 1024 - angle
    a.label("ndc_ang_jit")
    a.emit_hex("32 07 02 41 00 3F 04 41 00 20")  # d1 = (rng & 63) - 32
    a.emit_hex("D0 41 02 40 03 FF")     # d0 = (angle + jitter) & 0x3FF
    a.emit_hex("31 40 00 10")           # $10(a0) = initial heading angle!
    a.emit_hex("31 40 00 5C")           # $5C(a0) = initial eff_angle!

    # Chaos duration ($12) = 14 + dragon_idx*2 + ((rng>>8) & 15) -> 14..45f staggered peel-off!
    a.emit_hex("32 06 D2 46")           # d1 = idx * 2
    a.emit(0x0641, 14)
    a.emit_hex("34 07 E0 4A 02 42 00 0F")  # d2 = (rng >> 8) & 15
    a.emit_hex("D2 42")
    a.emit_hex("31 41 00 12")           # $12(a0) = chaos_dur!

    # Chaos phase ($16) = (rng >> 2) & 0x3FF
    a.emit_hex("32 07 E4 49 02 41 03 FF")
    a.emit_hex("31 41 00 16")
    # Chaos angular velocity ($18) = +-(22 + (rng & 15)), alternating sign by dragon_idx bit 0!
    a.emit_hex("32 07 02 41 00 0F")
    a.emit(0x0641, 22)
    a.emit_hex("08 06 00 00")           # btst #0, d6 (odd dragon -> negative helix!)
    a.beq("ndc_wpos")
    a.emit_hex("44 41")
    a.label("ndc_wpos")
    a.emit_hex("31 41 00 18")           # $18(a0) = wobble angular speed
    a.emit(0x317C, 155, 0x001A)         # $1A(a0) = initial wobble amplitude (155 angle units)

    # Controller ptr ($48), lane ground Y ($4C), speed variant ($4E), dmg ($52), chip ($53), team ($58)
    a.emit_hex("21 4D 00 48")           # move.l a5, $48(a0) (ctrl ptr)
    a.emit_hex("31 6A 00 9C 00 4C")     # $4C(a0) = owner.$9C (lane)
    a.emit_hex("32 06 02 41 00 01")     # d1 = idx & 1 (0=4.0px/f, 1=4.5px/f)
    a.emit_hex("31 41 00 4E")           # $4E(a0) = speed flag
    a.emit_hex("11 6D 00 50 00 52")     # $52(a0) = damage
    a.emit_hex("11 6D 00 51 00 53")     # $53(a0) = chip
    a.emit_hex("11 6A 00 6E 00 58")     # $58(a0) = owner team ($6E)

    # Init prev sample ($60/$62/$64) = spawn (X, Y, angle); seg_count ($5B) = 0 -> unfurls smoothly from Hiei's palm!
    a.emit_hex("31 68 00 40 00 60")     # prev.X = X
    a.emit_hex("31 68 00 44 00 62")     # prev.Y = Y
    a.emit_hex("31 40 00 64")           # prev.ang = heading (d0)
    a.emit(0x217C, 0x4452, 0x4147, 0x0068)  # move.l #"DRAG", $68(a0)

    # Increment spawned & active counters!
    a.emit_hex("52 2D 00 4D")           # spawned++
    a.emit_hex("52 2D 00 4F")           # active++

    # Launch roar SFX & black flame FX on dragon #0, #3, #6!
    a.emit_hex("4A 46")                 # dragon #0?
    a.bne("ndc_chk_wave_fx")
    a.emit_hex("11 FC 00 F0 A0 30")     # authentic 1994 Black Dragon roar SFX $F0!
    a.emit(0x31FC, 14, 0xF568)
    a.emit(0x31FC, 0x0180, 0xF56A)
    a.bra("ndc_flame_fx")
    a.label("ndc_chk_wave_fx")
    a.emit_hex("30 06 02 40 00 03")
    a.bne("ndc_done")
    a.movem_save(0xFFFE)
    a.emit(0x7000 | BODY_BOMB_BLAST_SFX)
    a.jsr_abs(FN_QUEUE_BATTLE_SFX)
    a.movem_rest(0x7FFF)
    a.label("ndc_flame_fx")
    a.movem_save(0xFFFE)
    a.emit_hex("2A 4A")                 # a5 = owner for FN_FX_BLACK_FLAME
    a.jsr_abs(FN_FX_BLACK_FLAME)
    a.movem_rest(0x7FFF)

    a.label("ndc_done")
    a.movem_rest(0x07FF)
    a.label("ndc_ret")
    a.rts()

    a.label("ndc_kill_pop")
    a.movem_rest(0x07FF)
    a.label("ndc_kill")
    a.jmp_abs(FN_OBJ_DESTROY)

    # =========================================================================
    # C. Helper: ndd_atan2_10bit (d0.w=dx, d1.w=dy -> d2.w=angle 0..1023)
    #    0=Up, 256=Right, 512=Down, 768=Left (matches ROM $034000 sin / $034200 cos!)
    # =========================================================================
    a.label("ndd_atan2_10bit")
    a.movem_save(0xDC00)                # save d0, d1, d3, d4, d5 (returns result in d2!)
    a.emit_hex("38 00 3A 01")           # d4=dx, d5=dy
    a.emit_hex("4A 40")
    a.bge("na_axp")
    a.emit_hex("44 40")                 # d0 = |dx|
    a.label("na_axp")
    a.emit_hex("4A 41")
    a.bge("na_ayp")
    a.emit_hex("44 41")                 # d1 = |dy|
    a.label("na_ayp")
    a.emit_hex("B0 41")                 # cmp.w ay, ax -> ax - ay
    a.bgt("na_xgt")
    # ax <= ay (closer to vertical axis: q_ang in 0..112)
    a.emit_hex("36 00 D6 43")           # d3 = 2*ax
    a.emit_hex("B6 41")                 # 2*ax vs ay
    a.bgt("na_q112")
    a.emit_hex("D6 43 B6 41")           # 4*ax vs ay
    a.bgt("na_q64")
    a.move_w_imm_d(0, 2)
    a.bra("na_quad")
    a.label("na_q64")
    a.move_w_imm_d(64, 2)
    a.bra("na_quad")
    a.label("na_q112")
    a.move_w_imm_d(112, 2)
    a.bra("na_quad")
    a.label("na_xgt")
    # ax > ay (closer to horizontal axis: q_ang in 144..256)
    a.emit_hex("36 01 D6 43")           # d3 = 2*ay
    a.emit_hex("B6 40")                 # 2*ay vs ax
    a.bgt("na_q144")
    a.emit_hex("D6 43 B6 40")           # 4*ay vs ax
    a.bgt("na_q192")
    a.move_w_imm_d(256, 2)
    a.bra("na_quad")
    a.label("na_q192")
    a.move_w_imm_d(192, 2)
    a.bra("na_quad")
    a.label("na_q144")
    a.move_w_imm_d(144, 2)

    # Map quadrant via d4=dx, d5=dy
    a.label("na_quad")
    a.emit_hex("4A 44")
    a.blt("na_left")
    a.emit_hex("4A 45")
    a.ble("na_ret")                     # dx>=0, dy<=0 -> Up-Right (0..256)
    a.move_w_imm_d(512, 3)              # dx>=0, dy>0  -> Down-Right (512 - q)
    a.emit_hex("96 42 34 03")
    a.bra("na_ret")
    a.label("na_left")
    a.emit_hex("4A 45")
    a.ble("na_ul")
    a.emit(0x0642, 512)                 # dx<0, dy>0   -> Down-Left (512 + q)
    a.bra("na_ret")
    a.label("na_ul")
    a.move_w_imm_d(1024, 3)             # dx<0, dy<=0  -> Up-Left ((1024 - q) & 1023)
    a.emit_hex("96 42 02 43 03 FF 34 03")
    a.label("na_ret")
    a.movem_rest(0x003B)                # restore d0, d1, d3, d4, d5
    a.rts()

    # =========================================================================
    # D. Helper: ndd_draw_piece (stack-allocated $58-byte render record, zero sub-slot!)
    #    Inputs: d0.w=vram_attr($24), d1.b=no_dma($27), d2.w=X, d3.w=Y,
    #            d4.w=meta_off($3C), d5.w=scale($3E), d6.b=depth($26)
    # =========================================================================
    a.label("ndd_draw_piece")
    a.movem_save(0xFFFE)
    a.emit(0x4FEF, 0xFFA8)              # lea -$58(sp), sp
    a.emit_hex("2A 4F 20 4F")           # movea.l sp, a5; movea.l sp, a0
    a.emit_hex("7E 15")                 # moveq #21, d7 (22 longs = $58 bytes)
    a.label("nddp_z")
    a.emit_hex("42 98")                 # clr.l (a0)+
    a._branch(0x51CF, "nddp_z")         # dbra d7, nddp_z
    a.move_l_imm_a5(ROM_NATIVE_FX_META, 0x1C)
    a.move_l_imm_a5(ROM_NATIVE_FX_BANK, 0x20)
    a.emit_hex("3B 40 00 24")           # $24(a5) = vram_attr (CRAM Line 2 + tile + H/V flip)
    a.emit_hex("1B 46 00 26")           # $26(a5) = depth
    a.emit_hex("1B 41 00 27")           # $27(a5) = NO-DMA flag (0=DMA once, 1=skip DMA!)
    a.emit_hex("3B 44 00 3C")           # $3C(a5) = meta word offset
    a.emit_hex("3B 45 00 3E")           # $3E(a5) = camera scale
    a.emit_hex("3B 42 00 40")           # $40(a5) = world X
    a.emit_hex("3B 43 00 44")           # $44(a5) = world Y
    a.jsr_abs(FN_CHECK_COLLIDE)         # 0x0156F0 world-to-screen projection
    a.jsr_abs(FN_OBJ_RENDER_RET)        # 0x001580 queue VDP sprite (+ DMA iff $27==0)
    a.emit(0x4FEF, 0x0058)              # lea $58(sp), sp
    a.movem_rest(0x7FFF)
    a.rts()

    # =========================================================================
    # E. Helper: ndd_draw_body_seg (d2.w=X, d3.w=Y, d0.w=angle, d1.b=no_dma, a5=dragon)
    #    Selects authentic Treasure 8-angle M43/M44/M45 body scales + H/V flip!
    # =========================================================================
    a.label("ndd_draw_body_seg")
    a.movem_save(0xFE80)                # save d0-d6, a0
    a.emit_hex("3E 00")                 # save angle in d7 -> wait: d7 not saved! Save d0 in d4 instead!
    a.buf = a.buf[:-6]                  # undo movem/move above; save d0-d7, a0 cleanly!
    a.movem_save(0xFF80)                # save d0-d7, a0
    a.emit_hex("3E 00")                 # d7.w = angle (0..1023)
    a.emit_hex("30 2D 00 50")           # d0.w = base body VDP attr ($50)
    # H-flip (bit 11 = 0x0800) if angle > 512
    a.emit(0x0C47, 0x0200)
    a.ble("ndbs_nhf")
    a.emit(0x0040, 0x0800)              # ori.w #$0800, d0
    a.label("ndbs_nhf")
    # V-flip (bit 12 = 0x1000) if ((angle + 256) & 1023) > 512
    a.emit_hex("38 07")                 # d4 = angle
    a.emit(0x0644, 0x0100)
    a.emit(0x0244, 0x03FF)
    a.emit(0x0C44, 0x0200)
    a.ble("ndbs_nvf")
    a.emit(0x0040, 0x1000)              # ori.w #$1000, d0
    a.label("ndbs_nvf")
    # Body meta offset from 8-sector table [0x5A, 0x58, 0x56, 0x58, 0x5A, 0x58, 0x56, 0x58]
    a.emit_hex("38 07")                 # d4 = angle
    a.emit(0x0644, 0x0040)
    a.emit(0x0244, 0x03FF)
    a.emit_hex("EE 44")                 # asr.w #7, d4 (0..7)
    a.movea_l_lbl(0, "nd_body_meta_tbl")
    a.emit_hex("7A 00 1A 30 40 00")     # moveq #0, d5; move.b (a0, d4.w), d5
    a.emit_hex("38 05")                 # d4.w = meta word offset
    a.emit_hex("3A 2D 00 54")           # d5.w = camera scale ($54)
    a.emit_hex("1C 2D 00 5A 54 06")     # d6.b = depth ($5A) + 2 (behind head!)
    a.bsr("ndd_draw_piece")
    a.movem_rest(0x01FF)                # restore d0-d7, a0
    a.rts()

    # =========================================================================
    # F. sub_obj_homing_dragon (lives in $FF9400..$FF9BFF, 0x80 bytes)
    # =========================================================================
    a.label("sub_obj_homing_dragon")
    a.emit_hex("4A 38 F5 50")           # tst.b $f550.w
    a.bmi("ndd_render")
    a.emit_hex("4A 38 F5 5A")           # tst.b $f55a.w
    a.bne("ndd_render")

    # Age & timeout check (205 frames max)
    a.emit_hex("52 6D 00 14")           # addq.w #1, $14(a5)
    a.cmpi_w_a5(205, 0x14)
    a.bge("ndd_expire")

    # Advance serpentine chaos phase ($16 += $18) & 0x3FF
    a.emit_hex("30 2D 00 18 D1 6D 00 16")
    a.emit(0x026D, 0x03FF, 0x0016)

    # Check Stage 1 (wild chaotic roaming) vs Stage 2 (relentless homing lock!)
    a.emit_hex("30 2D 00 14")           # d0 = age
    a.emit_hex("B0 6D 00 12")           # cmp.w chaos_dur, age
    a.bge("ndd_homing")

    # --- STAGE 1: Chaotic Random Curving + Arena Soft-Bounce ---
    a.emit_hex("30 2D 00 18 E4 40")     # d0 = wobble_speed >> 2 (gentle arc curve)
    a.emit_hex("D1 6D 00 10")           # heading += curve
    a.emit(0x026D, 0x03FF, 0x0010)
    # Soft boundary steer: if near edges, steer gently back toward screen center!
    a.emit_hex("30 2D 00 40")           # d0 = X
    a.emit_hex("32 38 A0 10")
    a.emit(0x0641, 28)
    a.emit_hex("B0 41")
    a.bge("ndd_s1_rx")
    a.move_w_imm_d(256, 2)              # steer Right
    a.bra("ndd_s1_turn")
    a.label("ndd_s1_rx")
    a.emit_hex("32 38 A0 12")
    a.emit(0x0441, 28)
    a.emit_hex("B0 41")
    a.ble("ndd_s1_ty")
    a.move_w_imm_d(768, 2)              # steer Left
    a.bra("ndd_s1_turn")
    a.label("ndd_s1_ty")
    a.emit_hex("30 2D 00 44 32 2D 00 4C")  # Y vs ground
    a.emit(0x0441, 130)
    a.emit_hex("B0 41")
    a.bge("ndd_s1_by")
    a.move_w_imm_d(512, 2)              # steer Down
    a.bra("ndd_s1_turn")
    a.label("ndd_s1_by")
    a.emit_hex("32 2D 00 4C")
    a.emit(0x0441, 20)
    a.emit_hex("B0 41")
    a.ble("ndd_integrate")
    a.move_w_imm_d(0, 2)                # steer Up
    a.label("ndd_s1_turn")
    a.move_w_imm_d(40, 3)               # fast arena wall turn
    a.bra("ndd_steer_step")

    # --- STAGE 2: Relentless Homing Dive onto Closest Opposing Fighter! ---
    a.label("ndd_homing")
    # Smoothly tighten wobble amplitude down to 36 (living slither!)
    a.cmpi_w_a5(36, 0x1A)
    a.ble("ndd_amp_ok")
    a.emit(0x046D, 4, 0x001A)           # subi.w #4, $1A(a5)
    a.label("ndd_amp_ok")

    # Find closest active opposing fighter on same lane ($4C) with HP > 0 -> a2
    a.movea_l_imm(2, 0)                 # best a2 = 0
    a.move_w_imm_d(0x7FFF, 3)           # best |dx|
    a.movea_l_imm(0, 0x00FF8400)
    a.emit_hex("7E 03")                 # d7 = 3 (4 seats)
    a.label("ndd_fe_loop")
    a.emit_hex("4A 68 00 04")
    a.beq("ndd_fe_next")
    a.emit_hex("4A 68 00 78")           # HP > 0?
    a.ble("ndd_fe_next")
    a.emit_hex("10 2D 00 58 B0 28 00 6E")  # opposing team?
    a.beq("ndd_fe_next")
    a.emit_hex("30 2D 00 4C B0 68 00 9C")  # same lane?
    a.bne("ndd_fe_next")
    a.emit_hex("30 28 00 40 90 6D 00 40")
    a.bge("ndd_fe_abs")
    a.emit_hex("44 40")
    a.label("ndd_fe_abs")
    a.emit_hex("B0 43")
    a.bge("ndd_fe_next")
    a.emit_hex("36 00 24 48")           # best = d0, a2 = a0
    a.label("ndd_fe_next")
    a.emit_hex("D1 FC 00 00 04 00")
    a._branch(0x51CF, "ndd_fe_loop")

    a.emit_hex("20 0A")                 # found enemy?
    a.beq("ndd_integrate")
    # Compute target vector (dx = enemy.X - X, dy = (enemy.Y - 28) - Y) -> target angle in d2
    a.emit_hex("30 2A 00 40 90 6D 00 40")  # d0 = dx
    a.emit_hex("32 2A 00 44")
    a.emit(0x0441, 28)
    a.emit_hex("92 6D 00 44")           # d1 = dy
    a.bsr("ndd_atan2_10bit")            # d2 = target angle (0..1023)
    a.move_w_imm_d(34, 3)               # turn rate = 34/1024 (~12 deg/frame)

    # Shortest-arc angular turn: move $10(a5) toward d2.w by at most d3.w
    a.label("ndd_steer_step")
    a.emit_hex("30 02 90 6D 00 10")     # d0 = target - heading
    a.emit(0x0240, 0x03FF)              # d0 = (target - heading) & 0x3FF (0..1023)
    a.beq("ndd_integrate")
    a.emit(0x0C40, 0x0200)              # <= 512 -> turn clockwise (+)
    a.bgt("ndd_turn_ccw")
    a.emit_hex("B0 43")                 # cmp.w turn_rate, diff
    a.ble("ndd_cw_add")
    a.emit_hex("30 03")
    a.label("ndd_cw_add")
    a.emit_hex("D1 6D 00 10")
    a.bra("ndd_ang_wrap")
    a.label("ndd_turn_ccw")
    a.move_w_imm_d(1024, 1)
    a.emit_hex("92 40")                 # d1 = 1024 - diff
    a.emit_hex("B2 43")
    a.ble("ndd_ccw_sub")
    a.emit_hex("32 03")
    a.label("ndd_ccw_sub")
    a.emit_hex("93 6D 00 10")
    a.label("ndd_ang_wrap")
    a.emit(0x026D, 0x03FF, 0x0010)

    # --- VELOCITY INTEGRATION (Treasure exact sin/cos tables @ $034000/$034200!) ---
    a.label("ndd_integrate")
    # Compute serpentine wobble = (sin(phase) >> 7) * amp >> 7
    a.emit_hex("30 2D 00 16 D0 40")     # d0 = phase * 2
    a.movea_l_imm(0, ROM_SIN_TABLE)
    a.emit_hex("32 30 00 00")           # d1 = sin(phase) (-16384..16384)
    a.emit_hex("EE 41")                 # asr.w #7, d1 (-128..128)
    a.emit(0xC3ED, 0x001A)              # muls.w $1A(a5), d1
    a.emit_hex("EE 81")                 # asr.l #7, d1 (-amp..+amp)
    a.emit_hex("D2 6D 00 10")           # add.w $10(a5), d1
    a.emit(0x0241, 0x03FF)              # d1.w = effective flight angle (0..1023)
    a.emit_hex("3B 41 00 5C")           # save eff_angle in $5C(a5) for Head H-flip & body trail!
    a.emit_hex("30 01 D0 40")           # d0 = eff_angle * 2

    # vx = sin[ang] << 4 (4.0 px/f; +12.5% = 4.5 px/f if $4E != 0 -> seamless 16-18px body scales!)
    a.emit_hex("32 30 00 00 48 C1 E9 81")  # move.w (a0,d0.w), d1; ext.l d1; asl.l #4, d1
    a.emit_hex("4A 6D 00 4E")
    a.beq("ndd_vx_ok")
    a.emit_hex("24 01 E6 82 D2 82")     # d1 += d1 >> 3 (4.5 px/f)
    a.label("ndd_vx_ok")
    a.emit_hex("D3 AD 00 40")           # X += vx

    # vy = -(cos[ang] << 4)
    a.movea_l_imm(0, ROM_COS_TABLE)
    a.emit_hex("32 30 00 00 48 C1 E9 81")
    a.emit_hex("4A 6D 00 4E")
    a.beq("ndd_vy_ok")
    a.emit_hex("24 01 E6 82 D2 82")
    a.label("ndd_vy_ok")
    a.emit_hex("93 AD 00 44")           # Y -= cos*speed

    # Clamp Y inside [ground - 144 .. ground - 10] & X inside [$A010-16 .. $A012+16]
    a.emit_hex("30 2D 00 4C")
    a.emit(0x0440, 10)
    a.emit_hex("B0 6D 00 44")
    a.bge("ndd_yhi")
    a.emit_hex("3B 40 00 44 42 6D 00 46")
    a.label("ndd_yhi")
    a.emit_hex("30 2D 00 4C")
    a.emit(0x0440, 144)
    a.emit_hex("B0 6D 00 44")
    a.ble("ndd_xlo")
    a.emit_hex("3B 40 00 44 42 6D 00 46")
    a.label("ndd_xlo")
    a.emit_hex("30 38 A0 10")
    a.emit(0x0440, 16)
    a.emit_hex("B0 6D 00 40")
    a.ble("ndd_xhi")
    a.emit_hex("3B 40 00 40 42 6D 00 42")
    a.label("ndd_xhi")
    a.emit_hex("30 38 A0 12")
    a.emit(0x0640, 16)
    a.emit_hex("B0 6D 00 40")
    a.bge("ndd_trail")
    a.emit_hex("3B 40 00 40 42 6D 00 42")

    # --- 6-SEGMENT SERPENTINE BODY SHIFT (every 4 frames -> authentic Treasure 16px scale spacing, ~105px flowing tail!) ---
    a.label("ndd_trail")
    a.emit_hex("52 2D 00 59")           # $59++
    a.cmpi_b_a5(4, 0x59)
    a.blt("ndd_hit_chk")
    a.clr_b_a5(0x59)
    # Shift seg[0..4] ($1C..$39) -> seg[1..5] ($22..$3F): 15 words backwards!
    a.emit_hex("41 ED 00 3A")           # lea $3A(a5), a0
    a.emit_hex("43 ED 00 40")           # lea $40(a5), a1
    a.emit_hex("70 0E")                 # moveq #14, d0 (15 words = 30 bytes)
    a.label("ndd_tshift")
    a.emit_hex("33 20")                 # move.w -(a0), -(a1)
    a._branch(0x51C8, "ndd_tshift")     # dbra d0, ndd_tshift
    # seg[0] ($1C..$21) = prev ($60..$65) so seg[0] is ALWAYS 16..28px behind head (never wasted at 0px!)
    a.emit_hex("2B 6D 00 60 00 1C")     # move.l $60(a5), $1C(a5) (X, Y)
    a.emit_hex("3B 6D 00 64 00 20")     # move.w $64(a5), $20(a5) (ang)
    # prev ($60..$65) = current head (X, Y, eff_angle)
    a.emit_hex("3B 6D 00 40 00 60")     # prev.X = head.X
    a.emit_hex("3B 6D 00 44 00 62")     # prev.Y = head.Y
    a.emit_hex("3B 6D 00 5C 00 64")     # prev.ang = eff_angle
    # Unfurl body smoothly from Hiei's palm: seg_count ($5B) grows 0 -> 6!
    a.cmpi_b_a5(6, 0x5B)
    a.bge("ndd_hit_chk")
    a.emit_hex("52 2D 00 5B")           # addq.b #1, $5B(a5)

    # --- IMPACT COLLISION CHECK (grace age >= 12 frames) ---
    a.label("ndd_hit_chk")
    a.cmpi_w_a5(12, 0x14)
    a.blt("ndd_render")
    a.movea_l_imm(2, 0x00FF8400)
    a.emit_hex("7E 03")                 # d7 = 3 (4 seats)
    a.label("ndd_hc_loop")
    a.emit_hex("4A 6A 00 04")
    a.beq("ndd_hc_next")
    a.emit_hex("4A 6A 00 78")           # HP > 0?
    a.ble("ndd_hc_next")
    a.emit_hex("10 2D 00 58 B0 2A 00 6E")  # opposing team?
    a.beq("ndd_hc_next")
    a.emit_hex("30 2D 00 4C B0 6A 00 9C")  # same lane?
    a.bne("ndd_hc_next")
    # |dragon.X - enemy.X| <= 24
    a.emit_hex("30 2D 00 40 90 6A 00 40")
    a.bge("ndd_hdx")
    a.emit_hex("44 40")
    a.label("ndd_hdx")
    a.emit(0x0C40, 24)
    a.bgt("ndd_hc_next")
    # |dragon.Y - (enemy.Y - 28)| <= 34
    a.emit_hex("30 2D 00 44 32 2A 00 44")
    a.emit(0x0441, 28)
    a.emit_hex("90 41")
    a.bge("ndd_hdy")
    a.emit_hex("44 40")
    a.label("ndd_hdy")
    a.emit(0x0C40, 34)
    a.bgt("ndd_hc_next")

    # *** DRAGON HIT!! Check Guard ($5D==4 && ($5F==0x2C || $5F==0x2D)) vs Clean Impact! ***
    a.emit_hex("0C 2A 00 04 00 5D")
    a.bne("ndd_clean_hit")
    a.emit_hex("0C 2A 00 2C 00 5F")
    a.beq("ndd_guard_hit")
    a.emit_hex("0C 2A 00 2D 00 5F")
    a.bne("ndd_clean_hit")

    # Guarded chip hit
    a.label("ndd_guard_hit")
    a.emit_hex("70 00 10 2D 00 53")     # d0 = chip damage
    a.emit_hex("91 6A 00 78")
    a.emit_hex("4A 6A 00 78")
    a.ble("ndd_ko_enemy")
    a.movem_save(0xFFFE)
    a.emit_hex("3A 2D 00 40 3C 2D 00 44")
    a.jsr_abs(FN_FX_HIT_SPARK)
    a.movem_rest(0x7FFF)
    a.emit_hex("11 FC 00 77 A0 30")     # guard clash SFX $77
    a.bra("ndd_despawn")

    # Clean unblocked dragon hit + juggle blowback (crisp spark on mid-hits -> zero VDP scanline dropout; colossal blast on KO!)
    a.label("ndd_clean_hit")
    a.emit_hex("70 00 10 2D 00 52")     # d0 = full dragon damage
    a.emit_hex("91 6A 00 78")           # sub.w d0, $78(a2)
    a.emit(0x31FC, 6, 0xF568)
    a.emit(0x31FC, 0x0120, 0xF56A)
    a.emit_hex("4A 6A 00 78")
    a.ble("ndd_ko_enemy")
    a.movem_save(0xFFFE)
    a.emit_hex("3A 2D 00 40 3C 2D 00 44")
    a.jsr_abs(FN_FX_HIT_SPARK)          # crisp 1-sprite explosion spark (VDP scanline safe!)
    a.emit(0x7000 | BODY_BOMB_BLAST_SFX)
    a.jsr_abs(FN_QUEUE_BATTLE_SFX)
    a.movem_rest(0x7FFF)
    # Respect Younger Toguro 100% Ultimate ($5D==0x49) & Super Armor ($64 bit 4):
    # Full damage + blast SFX + spark + camera shake (and slow-mo KO if HP<=0), without unfairly breaking 100% form!
    a.emit_hex("0C 2A 00 49 00 5D")     # cmpi.b #$49, $5D(a2) (Younger Toguro 100% Ultimate!)
    a.beq("ndd_armor_tank")
    a.emit(0x082A, 0x0004, 0x0064)      # btst #4, $64(a2) (Super Armor!)
    a.bne("ndd_armor_tank")
    # Crisp juggle blowback!
    a.movem_save(0xFFFE)
    a.emit_hex("28 4A")                 # a4 = victim
    a.jsr_abs(FN_HIT_BLOWBACK)
    a.movem_rest(0x7FFF)
    a.emit(0x257C, 0xFFFC, 0x8000, 0x0014)  # vy = -3.5 px/f juggle pop
    a.emit(0x157C, 0x0004, 0x0069)      # 4f hitstop
    a.bra("ndd_despawn")

    a.label("ndd_armor_tank")
    a.emit(0x157C, 0x0003, 0x0069)      # 3f visceral impact crunch while staying in 100% / Super Armor form!
    a.bra("ndd_despawn")

    # Authentic slow-mo KO with colossal Black Dragon blast!
    a.label("ndd_ko_enemy")
    a.movem_save(0xFFFE)
    a.emit_hex("3A 2D 00 40 3C 2D 00 44")
    a.jsr_abs(FN_FX_DRAGON_BLAST)       # colossal multi-ball blast on KO!
    a.emit(0x7000 | BODY_BOMB_BLAST_SFX)
    a.jsr_abs(FN_QUEUE_BATTLE_SFX)
    a.movem_rest(0x7FFF)
    a.emit_hex("35 7C FF FF 00 78")     # move.w #-1, $78(a2)
    a.movem_save(0xFFFE)
    a.emit_hex("28 4A")
    a.jsr_abs(FN_FIGHTER_KO_SFX)        # 0x01FA70 KO scream + slow-mo!
    a.movem_rest(0x7FFF)
    a.emit_hex("15 7C 00 05 00 5D")
    a.emit_hex("15 7C 00 25 00 5F")
    a.emit_hex("25 7C 00 00 38 00 00 4C")
    a.emit_hex("25 7C FF FA 00 00 00 14")
    a.emit_hex("25 7C 00 02 40 00 00 10")
    a.emit_hex("0C 2A 00 00 00 61")
    a.bne("ndd_ko_dir")
    a.emit_hex("25 7C FF FD C0 00 00 10")
    a.label("ndd_ko_dir")
    a.emit_hex("42 2A 00 59 15 7C 00 08 00 5A 15 7C 00 FF 00 5B")
    a.emit_hex("42 2A 00 60 42 2A 00 64 42 2A 00 77")
    a.emit_hex("15 7C 00 20 00 6C 15 7C 00 20 00 6D")
    a.bra("ndd_despawn")

    a.label("ndd_hc_next")
    a.emit_hex("D5 FC 00 00 04 00")
    a._branch(0x51CF, "ndd_hc_loop")

    # --- 7-PIECE ZERO-DMA-OVERFLOW STACK RENDER (Tail seg[5]..seg[0] -> Roaring Head M38) ---
    # Split ctrl.$4A bits: bit 0 = Head (24t) DMA'd this frame, bit 1 = Body (27t) DMA'd this frame -> constant 51t/f!
    a.label("ndd_render")
    a.emit_hex("2F 0B")                 # move.l a3, -(sp) (preserve caller a3!)
    a.emit_hex("24 6D 00 48")           # a2 = ctrl ptr

    # 1. Draw seg_count ($5B, 0..6) sinuous 8-angle Body Segments from tail tip to neck!
    a.emit_hex("7C 00 1C 2D 00 5B")     # moveq #0, d6; move.b $5B(a5), d6
    a.beq("ndd_draw_head")
    a.emit_hex("30 06 D0 40 D0 46 D0 40")  # d0 = seg_count * 6
    a.emit_hex("47 ED 00 1C")           # lea $1C(a5), a3
    a.emit_hex("D6 C0")                 # adda.w d0, a3 (points just past seg[seg_count-1])
    a.emit_hex("53 46")                 # subq.w #1, d6 (dbra loop counter)
    a.label("ndd_bseg_loop")
    a.emit_hex("30 23 36 23 34 23")     # move.w -(a3), d0 (ang); -(a3), d3 (Y); -(a3), d2 (X)
    a.emit_hex("72 01")                 # default d1 = 1 (no_dma)
    a.emit_hex("2E 0A")                 # move.l a2, d7 (test ctrl ptr != 0 without clobbering d0/d1!)
    a.beq("ndd_bseg_go")
    a.emit_hex("4A 6A 00 04")           # ctrl active?
    a.beq("ndd_bseg_go")
    a.emit(0x082A, 0x0001, 0x004A)      # btst #1, $4A(a2) (Body already DMA'd this frame?)
    a.bne("ndd_bseg_go")
    a.emit_hex("B4 78 A0 10")           # cmp.w $A010.w, d2 (visible horizontally?)
    a.blt("ndd_bseg_go")
    a.emit_hex("B4 78 A0 12")
    a.bgt("ndd_bseg_go")
    a.emit(0x08EA, 0x0001, 0x004A)      # bset #1, $4A(a2) (claim Body 27t DMA!)
    a.emit_hex("72 00")                 # d1 = 0 (DMA Body 27t once!)
    a.label("ndd_bseg_go")
    a.bsr("ndd_draw_body_seg")
    a._branch(0x51CE, "ndd_bseg_loop")  # dbra d6, ndd_bseg_loop

    # 2. Draw Roaring Black Dragon Head (M38, meta 0x4C, H-flip when eff_angle > 512!)
    a.label("ndd_draw_head")
    a.emit_hex("72 01")                 # default d1 = 1 (no_dma)
    a.emit_hex("2E 0A")                 # move.l a2, d7 (test ctrl ptr != 0!)
    a.beq("ndd_head_go")
    a.emit_hex("4A 6A 00 04")
    a.beq("ndd_head_go")
    a.emit(0x082A, 0x0000, 0x004A)      # btst #0, $4A(a2) (Head already DMA'd this frame?)
    a.bne("ndd_head_go")
    a.emit_hex("30 2D 00 40")
    a.emit_hex("B0 78 A0 10")
    a.blt("ndd_head_go")
    a.emit_hex("B0 78 A0 12")
    a.bgt("ndd_head_go")
    a.emit(0x08EA, 0x0000, 0x004A)      # bset #0, $4A(a2) (claim Head 24t DMA!)
    a.emit_hex("72 00")                 # d1 = 0 (DMA Head 24t once!)
    a.label("ndd_head_go")
    a.emit_hex("30 2D 00 56")           # d0 = Head VDP attr ($56)
    a.cmpi_w_a5(0x0200, 0x5C)           # eff_angle > 512 (flying left)?
    a.ble("ndd_head_r")
    a.emit(0x0040, 0x0800)              # set H-flip bit 11
    a.label("ndd_head_r")
    a.emit_hex("34 2D 00 40 36 2D 00 44")  # d2=X, d3=Y
    a.move_w_imm_d(0x004C, 4)           # meta #38 = word offset 0x4C
    a.emit_hex("3A 2D 00 54")           # d5 = camera scale ($54)
    a.emit_hex("1C 2D 00 5A")           # d6 = depth ($5A)
    a.bsr("ndd_draw_piece")
    a.emit_hex("26 5F")                 # move.l (sp)+, a3
    a.rts()

    a.label("ndd_expire")
    a.movem_save(0xFFFE)
    a.emit_hex("3A 2D 00 40 3C 2D 00 44")
    a.jsr_abs(FN_FX_HIT_SPARK)
    a.movem_rest(0x7FFF)
    a.label("ndd_despawn")
    a.emit_hex("24 6D 00 48 20 0A")     # a2 = ctrl ptr
    a.beq("ndd_kill")
    a.emit_hex("4A 6A 00 04")
    a.beq("ndd_kill")
    a.emit_hex("4A 2A 00 4F")
    a.beq("ndd_kill")
    a.emit_hex("53 2A 00 4F")           # ctrl.active_count--
    a.label("ndd_kill")
    a.jmp_abs(FN_OBJ_DESTROY)

    # Constant lookup tables (strictly word-aligned!)
    # Alternating Sky / Low / Back-Arc / High-Diag angles -> prevents scanline clustering across 9 dragons!
    a.align_even()
    a.label("nd_launch_angles")
    for ang in (32, 368, 920, 144, 432, 840, 80, 320, 224, 256):
        a.emit(ang & 0xFFFF)
    a.label("nd_body_meta_tbl")
    a.emit_bytes(bytes([0x5A, 0x58, 0x56, 0x58, 0x5A, 0x58, 0x56, 0x58]))
    a.align_even()


def uses_body_bombs(skills: dict[str, Any]) -> bool:
    return any(action["op"] == "equip_body_bombs"
               for skill in skills.values() if skill.get("enabled") and skill.get("behavior") == "custom_script"
               for rule in skill["script"]["rules"] for action in rule["actions"])


def uses_bomb_wave(skills: dict[str, Any]) -> bool:
    return any(action["op"] == "spawn_fx_burst" and action.get("kind") == "bomb_wave"
               for skill in skills.values() if skill.get("enabled") and skill.get("behavior") == "custom_script"
               for rule in skill["script"]["rules"] for action in rule["actions"])


def uses_bomb_orbits(skills: dict[str, Any], *, style: str | None = None, launch: bool = False,
                    impact_style: str | None = None) -> bool:
    return any(action["op"] == "equip_body_bombs" and action.get("charges") == 2
               and (style is None or action.get("orbit_style") == style)
               and (not launch or action.get("launch_on_hit"))
               and (impact_style is None or action.get("impact_style") == impact_style)
               for skill in skills.values() if skill.get("enabled") and skill.get("behavior") == "custom_script"
               for rule in skill["script"]["rules"] for action in rule["actions"])


def emit_bomb_overlay(a: Any, char_id: int, arena: dict[str,int], *, spiked: bool,
                      layered: bool, dark_blast: bool) -> None:
    orbit_steps = BODY_BOMB_SPIKED_STEPS if spiked else BODY_BOMB_ORBIT_STEPS
    a.label("body_bombs_draw")
    a.jsr_abs(FN_DRAW_SPRITE)
    a.emit(0x40E7)
    a.cmpi_w_a5(char_id,0x20)
    a.bne("bombs_draw_exit")
    a.movem_save(0xFFFE)
    a.emit(0x4A2D,BODY_BOMB_COUNT)
    a.beq("bombs_draw_impact")
    a.emit(0x4A6D,0x78)
    a.ble("bombs_draw_impact")
    a.emit(0x522D,BODY_BOMB_PHASE)
    a.emit_hex("78 00 18 2D")
    a.emit(BODY_BOMB_PHASE)
    a.emit(0x0244,63,0xE24C if spiked else 0xE44C,0xD844)  # One cycle per 64 frames.
    a.move_w_imm_d(BODY_BOMB_ORBIT_VRAM,0)
    a.emit_hex("34 2D 00 40 36 2D 00 44")
    a.emit(0x0443,46 if layered else 49 if spiked else 43)
    if layered:
        a.emit(0x3E04)  # Retain the first bomb's phase for its opposite partner.
        a.bsr("draw_layered_bomb")
        a.cmpi_b_a5(2,BODY_BOMB_COUNT)
        a.bne("bombs_draw_impact")
        a.emit(0x3807,0x0844,5)  # Add half a cycle modulo 32; D4 is a word offset.
        a.bsr("draw_layered_bomb")
    else:
        a.emit(0x0644,2*BODY_BOMB_ORBIT_META)
        a.cmpi_b_a5(1,BODY_BOMB_COUNT)
        a.bne("bombs_draw_orbit")
        a.emit(0x0644,2*orbit_steps)
        a.label("bombs_draw_orbit")
        a.emit(0x1C2D,0x26)
        a.bsr("draw_bomb_sprite")

    a.label("bombs_draw_impact")
    a.emit(0x4A2D,BODY_BOMB_FLASH)
    a.beq("bombs_draw_restore")
    if dark_blast:
        # Queue the cue at the same update phase as the native projectile impact.
        a.cmpi_b_a5(sum(BODY_BOMB_BLAST_TICKS),BODY_BOMB_FLASH)
        a.bne("bombs_tick_impact")
        a.emit(0x7000 | BODY_BOMB_BLAST_SFX)
        a.jsr_abs(FN_QUEUE_BATTLE_SFX)
        a.label("bombs_tick_impact")
    a.emit(0x532D,BODY_BOMB_FLASH)
    a.move_w_imm_d(BODY_BOMB_ORBIT_VRAM + (BODY_BOMB_SPIKED_TILES if spiked else 1),0)
    orbit_slots = orbit_steps if layered else 2 * orbit_steps
    a.move_w_imm_d(2 * (BODY_BOMB_ORBIT_META + orbit_slots),4)
    if dark_blast:
        remaining = sum(BODY_BOMB_BLAST_TICKS)
        for duration in BODY_BOMB_BLAST_TICKS[:-1]:
            remaining -= duration
            a.cmpi_b_a5(remaining,BODY_BOMB_FLASH)
            a.bcc("bombs_impact_position")
            a.emit(0x5444)  # Advance the word offset to the next explosion frame.
        a.label("bombs_impact_position")
    elif spiked:
        a.cmpi_b_a5(12,BODY_BOMB_FLASH)
        a.bcc("bombs_impact_position")
        a.emit(0x5444)  # Next meta-sprite: the same impact tiles spread outwards.
        a.label("bombs_impact_position")
    a.emit(0x342D,BODY_BOMB_IMPACT_X,0x362D,BODY_BOMB_IMPACT_Y)
    a.emit(0x1C2D,0x26)
    if layered:
        a.emit(0x5106)  # Place the blast in front of the contact point.
    a.bsr("draw_bomb_sprite")
    a.label("bombs_draw_restore")
    a.movem_rest(0x7FFF)
    a.label("bombs_draw_exit")
    a.emit(0x44DF)  # Restore the native draw call's condition codes.
    a.rts()

    if layered:
        a.label("draw_layered_bomb")
        a.emit(0x1C2D,0x26,0x0804,5)
        a.bne("bomb_behind_fighter")
        a.emit(0x5906)  # Lower native depth is in front of the fighter.
        a.bra("bomb_layer_set")
        a.label("bomb_behind_fighter")
        a.emit(0x5806)
        a.label("bomb_layer_set")
        a.emit(0x0644,2 * BODY_BOMB_ORBIT_META)
        a.bra("draw_bomb_sprite")

    # Render-only native sprite record: world X/Y in D2/D3, meta offset in D4,
    # depth in D6 and reserved tile offset in D0. It does not take an attack slot.
    a.label("draw_bomb_sprite")
    a.movem_save(0xFFFE)
    a.emit_hex("32 2D 00 24 02 41 E7 FF D0 41 3A 2D 00 3E")
    a.emit(0x4FEF,0xFFA8,0x2A4F,0x204F)  # Zero a temporary $58-byte draw record.
    a.emit(0x7200,0x7E15)
    a.label("bombs_zero_draw")
    a.emit(0x20C1)
    a._branch(0x51CF,"bombs_zero_draw")
    a.move_l_imm_a5(int(arena["fx_meta"]),0x1C)
    a.move_l_imm_a5(int(arena["fx_bank"]),0x20)
    a.emit_hex("3B 40 00 24 1B 46 00 26 3B 44 00 3C 3B 45 00 3E 3B 42 00 40 3B 43 00 44")
    a.jsr_abs(0x0156F0)  # Native world-to-screen projection.
    a.jsr_abs(FN_OBJ_RENDER_RET)
    a.emit(0x4FEF,0x0058)
    a.movem_rest(0x7FFF)
    a.rts()


def emit_body_bomb_hooks(a: Any, skills: dict[str, Any], char_id: int, arena: dict[str,int]) -> None:
    if not uses_body_bombs(skills):
        return

    orbiting = uses_bomb_orbits(skills)
    layered = uses_bomb_orbits(skills, style="spiked_depth")
    spiked = layered or uses_bomb_orbits(skills, style="spiked")
    launch = uses_bomb_orbits(skills, launch=True)
    dark_blast = uses_bomb_orbits(skills, impact_style="dark_blast")
    a.label("body_bombs_round_reset")
    if orbiting:
        a.clr_w_a5(BODY_BOMB_IMPACT_Y)
        a.clr_l_a5(BODY_BOMB_PHASE)
    a.clr_w_a5(BODY_BOMBS_BONUS)
    a.move_w_imm_a5(223, 0x78)
    a.rts()

    # The engine calls this only on the unblocked damage path. A3 is the
    # attack source, A4 is the defender, and D0 is the native hit damage.
    a.label("body_bombs_hit")
    a.emit(0x4A40)
    a.ble("bb_apply")
    a.emit(0x0C6B, char_id, 0x0020)
    a.bne("bb_apply")
    a.emit(0x4A2B if orbiting else 0x4A6B, BODY_BOMBS_BONUS)
    a.beq("bb_apply")
    a.emit(0x4A6C, 0x0078)
    a.ble("bb_apply")
    # Intrinsic early blasts in a confirmed combo leave carried bombs for its finisher.
    for index, skill in enumerate(skills.values()):
        if not skill.get("enabled") or skill.get("behavior") != "custom_script":
            continue
        threshold = skill["script"].get("body_bombs_from_kf")
        if threshold is None:
            continue
        next_skill = f"bb_chain_{index}"
        a.emit(0x0C2B, 0x21, 0x5D)
        a.bne(next_skill)
        a.emit(0x0C2B, int(skill["anim_id"]), 0x5F)
        a.bne(next_skill)
        a.emit(0x0C2B, threshold, 0x59)
        a.bcs("bb_apply")
        a.label(next_skill)
    a.movem_save(0x7FFE)  # D1-D7 / A0-A6
    a.emit(0x320B, 0x0241, 0x03FF)  # Only the main fighter, never its sub-objects.
    a.bne("bb_restore")
    a.emit(0x320C, 0x0241, 0x03FF)
    a.bne("bb_restore")
    if orbiting:
        a.emit(0x7200,0x122B,BODY_BOMB_DAMAGE)
        if launch:
            a.emit(0x0241,0x007F)
        a.emit(0xD041)
        a.emit(0x532B,BODY_BOMB_COUNT)
        if dark_blast:
            # A1 and A2 are the colliding boxes. Match the native contact-point projection.
            a.emit(0x3229,0xA200,0xD26A,0xA400,0xE241,0x3741,BODY_BOMB_IMPACT_X)
            a.emit(0x3229,0xA204,0xD26A,0xA404,0xE241,0x3741,BODY_BOMB_IMPACT_Y)
            a.emit(0x177C,sum(BODY_BOMB_BLAST_TICKS),BODY_BOMB_FLASH)
        else:
            a.emit(0x376C,0x0040,BODY_BOMB_IMPACT_X,0x322C,0x0044)
            a.emit(0x0441,35,0x3741,BODY_BOMB_IMPACT_Y)
            a.emit(0x177C,20 if spiked else 15,BODY_BOMB_FLASH)
        if launch:
            a.emit(0x082B,BODY_BOMB_LAUNCH_BIT,BODY_BOMB_DAMAGE)
            a.beq("bb_restore")
            a.emit(0x08EB,BODY_BOMB_LAUNCH_BIT,BODY_BOMB_FLASH)
        a.bra("bb_restore")
    else:
        a.emit(0xD06B, BODY_BOMBS_BONUS)  # Add to this hit before HP/KO handling.
        a.emit(0x426B, BODY_BOMBS_BONUS)
        emit_paired_bomb_burst(a)
    a.label("bb_restore")
    a.movem_rest(0x7FFE)
    a.label("bb_apply")
    a.emit_hex("91 6C 00 78 10 2B 00 66")  # Original HP subtract and stun load.
    a.rts()
    if orbiting:
        emit_bomb_overlay(a,char_id,arena,spiked=spiked,layered=layered,dark_blast=dark_blast)
    if launch:
        emit_bomb_launch(a,char_id)


def emit_bomb_launch(a: Any, char_id: int) -> None:
    a.label("body_bombs_launch")
    a.emit(0x0C6B,char_id,0x20)
    a.bne("bomb_launch_done")
    a.emit(0x08AB,BODY_BOMB_LAUNCH_BIT,BODY_BOMB_FLASH)
    a.beq("bomb_launch_done")
    a.emit(0x4A6C,0x78)  # A fatal hit keeps the native KO reaction.
    a.ble("bomb_launch_done")
    a.movem_save(0xFFFE)
    a.jsr_abs(FN_HIT_BLOWBACK)
    a.emit(0x297C,0xFFFA,0xC000,0x14)  # Launch up at 5.25 pixels per frame.
    a.emit(0x0C2C,0,0x61)
    a.bne("bomb_launch_right")
    a.emit(0x297C,0xFFFD,0x8000,0x10)
    a.bra("bomb_launch_hitstop")
    a.label("bomb_launch_right")
    a.emit(0x297C,0x0002,0x8000,0x10)
    a.label("bomb_launch_hitstop")
    for compare, move, actor in ((0x0C2B,0x177C,"attacker"), (0x0C2C,0x197C,"victim")):
        a.emit(compare,7,0x69)
        a.bcs(f"bomb_launch_{actor}_ready")
        a.emit(move,7,0x69)
        a.label(f"bomb_launch_{actor}_ready")
    a.movem_rest(0x7FFF)
    a.label("bomb_launch_done")
    a.emit_hex("D4 FC 00 10 B4 F8 A0 08")  # Resume the native collision iterator and its condition codes.
    a.rts()


def emit_paired_bomb_burst(a: Any) -> None:
    a.emit(0x3F00)                    # Preserve the augmented damage during FX allocation.
    a.emit(0x2A4B)                    # A5 = original fighter for spawn_mod_obj.
    for slot, tiles in ((1, 0x40), (2, 0x58), (3, 0x70)):
        a.move_l_imm_d((tiles << 16) | (slot << 8), 0)
        a.emit(0x4A6D, (slot << 8) + 4)
        a.beq("bb_spawn")
    # Spare the live attack objects. The native global FX pool can still
    # show both impacts when all three fighter sub-slots are occupied.
    for dx, dy in ((-12, -35), (12, -27)):
        a.movem_save(0xFFFE)
        a.emit_hex("3A 2C 00 40 3C 2C 00 44")
        a.emit(0x0445 if dx < 0 else 0x0645, abs(dx))
        a.emit(0x0446, -dy)
        a.jsr_abs(FN_FX_HIT_SPARK)
        a.movem_rest(0x7FFF)
    a.bra("bb_damage_saved")

    a.label("bb_spawn")
    a.move_l_lbl_to_d("sub_obj_once_fx", 1)
    a.emit_hex("34 2C 00 40 36 2C 00 44")
    a.emit(0x0443, 17)
    a.emit_hex("78 00 7A 00 7C 00 7E 00")
    a.move_w_imm_d(FX_ANIM_BODY_BOMBS_VISUAL, 6)
    a.bsr("spawn_mod_obj")
    a.label("bb_damage_saved")
    a.emit(0x301F)


def emit_skill_forge_helpers(a: Any, *, skills: dict[str, Any] | None = None) -> None:
    """Emit shared Skill-Forge 68000 subroutines into `arena['engine']` (only emitted when needed!).

    Subroutines emitted:
      - `sub_obj_forge_bolt`: Enhanced projectile sub-object supporting custom OR ROM-native FX,
        optional gravity (`$4C.l`), Y-homing (`$4A bit 1`, `$54.l`), pierce (`$4A bit 0`), and
        die-on-anim-end (`$4A bit 2`).
      - `forge_pick_auto_slot`: Advances `$4E(a5)` (0->1->2->0) and returns `0x0100 / 0x0200 / 0x0300` in `d0.w`.
      - `forge_time_stop`: Writes `d0.b` freeze frames into `$69(a1)` for every active enemy fighter.
      - `forge_reflect_scan`: Scans all 12 fighter sub-object slots (`$FF8400..$FF9000` + `$100/$200/$300`)
        and reflects matching enemy projectiles in-place!
    """
    if any(action.get("sound_delay")
           for skill in (skills or {}).values() if skill.get("enabled") and skill.get("behavior") == "custom_script"
           for rule in skill["script"]["rules"] for action in rule["actions"]):
        a.label("sub_obj_delayed_blast")
        a.emit(0x4A6D,0x48)
        a.beq("delayed_blast_draw")
        a.emit(0x536D,0x48)
        a.bne("delayed_blast_draw")
        a.emit(0x7000 | BODY_BOMB_BLAST_SFX)
        a.jsr_abs(FN_QUEUE_BATTLE_SFX)
        a.label("delayed_blast_draw")
        a.jmp_lbl("sub_obj_once_fx")

    # 1. sub_obj_forge_bolt
    a.label("sub_obj_forge_bolt")
    a.emit_hex("4A 38 F5 50")           # tst.b $f550.w
    a.bmi("fgb_draw")
    a.emit_hex("4A 38 F5 5A")           # tst.b $f55a.w
    a.bne("fgb_draw")
    a.clr_b_a5(0x6A)
    a.emit_hex("4A 6D 00 48")           # tst.w $48(a5): optional trap arming timer
    a.beq("fgb_active")
    a.emit_hex("53 6D 00 48")           # subq.w #1,$48(a5)
    a.bne("fgb_arming")
    a.emit_hex("1B 6D 00 4A 00 5F")     # Replace harmless sigil with the attack animation.
    a.clr_b_a5(0x59)
    a.clr_b_a5(0x60)
    a.move_b_imm_a5(0xFF, 0x5B)
    a.label("fgb_active")
    a.jsr_abs(FN_FX_ANIM_TICK)

    a.cmpi_b_a5(1, 0x60)
    a.bne("fgb_no_end")
    a.btst_b_a5(2, 0x4B)                # bit 2 = die_on_anim_end
    a.bne("fgb_kill")
    a.clr_b_a5(0x60)
    a.clr_b_a5(0x59)
    a.label("fgb_no_end")

    a.btst_b_a5(0, 0x4B)                # bit 0 = pierce
    a.bne("fgb_move")
    a.emit_hex("10 2D 00 89")           # move.b $89(a5), d0
    a.emit_hex("02 00 00 19")           # andi.b #$19, d0
    a.beq("fgb_move")
    a.btst_b_a5(3, 0x4B)
    a.beq("fgb_kill")
    a.jmp_lbl("sub_obj_impact")

    a.label("fgb_move")
    a.emit_hex("20 2D 00 4C")           # move.l $4C(a5), d0 (gravity)
    a.beq("fgb_no_grav")
    a.emit_hex("D1 AD 00 14")           # add.l d0, $14(a5)
    a.label("fgb_no_grav")

    a.btst_b_a5(1, 0x4B)                # bit 1 = homing_y
    a.beq("fgb_no_hom")
    a.movem_save(0xC020)                # save d0, d1, a2
    a.bsr("find_enemy")
    a.emit_hex("20 0A")
    a.beq("fgb_hom_done")
    a.emit_hex("30 2A 00 44")
    a.emit(0x0440, 0x001C)              # targetY = enemyY - 28
    a.emit_hex("22 2D 00 B0")           # d1 = homing accel ($B0 safe scratch; $54/$56 cleared by FN_CHECK_COLLIDE!)
    a.emit_hex("B0 6D 00 44")           # cmp.w $44(a5), d0 -> (targetY - myY)
    a.beq("fgb_hom_done")
    a.bgt("fgb_hom_down")
    a.emit_hex("93 AD 00 14")           # targetY < myY -> steer UP (sub accel)
    a.bra("fgb_hom_done")
    a.label("fgb_hom_down")
    a.emit_hex("D3 AD 00 14")           # targetY > myY -> steer DOWN (add accel)
    a.label("fgb_hom_done")
    a.movem_rest(0x0403)
    a.label("fgb_no_hom")

    a.emit_hex("20 2D 00 10 D1 AD 00 40")
    a.emit_hex("20 2D 00 14 D1 AD 00 44")

    a.emit_hex("4A AD 00 14")
    a.ble("fgb_chk_x")
    a.emit_hex("30 2D 00 9C B0 6D 00 44")
    a.bgt("fgb_chk_x")
    a.btst_b_a5(4, 0x4B)
    a.beq("fgb_kill")
    a.jmp_lbl("diag_ground_splash")

    a.label("fgb_chk_x")
    a.emit_hex("30 2D 00 40")
    a.emit_hex("32 38 A0 12")
    a.emit(0x0641, 0x0028)
    a.emit_hex("B0 41")
    a.bgt("fgb_kill")
    a.emit_hex("32 38 A0 10")
    a.emit(0x0441, 0x0028)
    a.emit_hex("B0 41")
    a.blt("fgb_kill")

    a.label("fgb_draw")
    a.jsr_abs(FN_DRAW_SPRITE)
    a.jsr_abs(FN_CHECK_COLLIDE)
    a.jmp_abs(FN_OBJ_RENDER_RET)

    a.label("fgb_arming")
    a.jsr_abs(FN_FX_ANIM_TICK)
    a.cmpi_b_a5(1, 0x60)
    a.bne("fgb_arming_draw")
    a.clr_b_a5(0x59)
    a.clr_b_a5(0x60)
    a.move_b_imm_a5(0xFF, 0x5B)
    a.label("fgb_arming_draw")
    a.jsr_abs(FN_DRAW_SPRITE)
    a.jmp_abs(FN_OBJ_RENDER_RET)

    a.label("fgb_kill")
    a.jmp_abs(FN_OBJ_DESTROY)

    # 2. forge_pick_auto_slot -> d0.l = (disjoint_vhi << 16) | slot_off
    #    slot 1: 0x0040_0100, slot 2: 0x0058_0200, slot 3: 0x0070_0300 (zero VRAM tile overlap!)
    a.label("forge_pick_auto_slot")
    a.emit_hex("70 00 10 2D 00 4E")
    a.emit_hex("52 00")
    a.emit_hex("0C 00 00 03")
    a.blt("fpas_ok")
    a.emit_hex("70 00")
    a.label("fpas_ok")
    a.emit_hex("1B 40 00 4E")
    a.emit_hex("0C 00 00 00")
    a.bne("fpas_s2")
    a.move_l_imm_d(0x00400100, 0)
    a.rts()
    a.label("fpas_s2")
    a.emit_hex("0C 00 00 01")
    a.bne("fpas_s3")
    a.move_l_imm_d(0x00580200, 0)
    a.rts()
    a.label("fpas_s3")
    a.move_l_imm_d(0x00700300, 0)
    a.rts()

    # 3. forge_time_stop: d0.b = freeze frames -> $69(a1) on all active enemies
    a.label("forge_time_stop")
    a.movem_save(0xE040)                # save d0-d2, a1
    a.movea_l_imm(1, 0x00FF8400)
    a.emit_hex("72 03")                 # moveq #3, d1
    a.label("fts_loop")
    a.emit_hex("B3 CD")                 # cmpa.l a5, a1
    a.beq("fts_next")
    a.emit_hex("4A 69 00 04")           # tst.w $4(a1)
    a.beq("fts_next")
    a.emit_hex("14 2D 00 6E")           # move.b $6E(a5), d2
    a.emit_hex("B4 29 00 6E")           # cmp.b $6E(a1), d2
    a.beq("fts_next")
    a.emit_hex("13 40 00 69")           # move.b d0, $69(a1)
    a.label("fts_next")
    a.emit_hex("D3 FC 00 00 04 00")     # adda.l #$400, a1
    a._branch(0x51C9, "fts_loop")       # dbra d1, fts_loop
    a.movem_rest(0x0207)                # restore d0-d2, a1
    a.rts()

    # 4. forge_reflect_scan: Spirit Mirror Reflector!
    a.label("forge_reflect_scan")
    a.movem_save(0xFFF0)                # save d0-d7, a0-a3
    a.movea_l_imm(0, 0x00FF8400)
    a.emit_hex("2F 3C 00 00 00 03")     # move.l #3, -(sp)
    a.label("frs_f_loop")
    a.emit_hex("22 48")                 # movea.l a0, a1
    a.emit_hex("D3 FC 00 00 01 00")     # adda.l #$100, a1
    a.emit_hex("2F 3C 00 00 00 02")     # move.l #2, -(sp)
    a.label("frs_s_loop")

    a.emit_hex("4A 69 00 04")           # tst.w $4(a1)
    a.beq("frs_s_next")
    a.emit_hex("10 2D 00 6E")           # move.b $6E(a5), d0
    a.emit_hex("B0 29 00 6E")           # cmp.b $6E(a1), d0
    a.beq("frs_s_next")
    a.emit_hex("30 2D 00 9C")           # move.w $9C(a5), d0
    a.emit_hex("B0 69 00 9C")           # cmp.w $9C(a1), d0
    a.bne("frs_s_next")
    # Also allow reflecting Hiei's native Black Dragon (SUB_11 @ 0x00013BB6), whose $10 is angle (can be 0)!
    a.emit(0x0CA9, 0x0001, 0x3BB6, 0x0000)  # cmpi.l #$00013BB6, $0(a1)
    a.beq("frs_s_range")
    a.emit_hex("4A A9 00 10")           # tst.l $10(a1) (moving projectile)
    a.beq("frs_s_next")

    a.label("frs_s_range")
    a.emit_hex("30 29 00 40")           # d0 = proj.X - caster.X
    a.emit_hex("90 6D 00 40")
    a.cmpi_b_a5(0, 0x61)
    a.beq("frs_dx_ok")
    a.emit_hex("44 40")                 # neg.w d0
    a.label("frs_dx_ok")
    a.emit_hex("B0 42")                 # cmp.w d2, d0 (<= front_range)
    a.bgt("frs_s_next")
    a.emit_hex("32 03 44 41")           # d1 = -back_range
    a.emit_hex("B0 41")
    a.blt("frs_s_next")

    a.emit_hex("30 29 00 44")           # d0 = |proj.Y - (caster.Y - 24)|
    a.emit_hex("32 2D 00 44")
    a.emit(0x0441, 0x0018)
    a.emit_hex("90 41")
    a.bge("frs_dy_pos")
    a.emit_hex("44 40")
    a.label("frs_dy_pos")
    a.emit_hex("B0 44")                 # cmp.w d4, d0 (<= range_y)
    a.bgt("frs_s_next")

    # Reflect!
    a.emit_hex("13 6D 00 6E 00 6E")     # $6E(a1) = $6E(a5)
    a.emit_hex("10 2D 00 70 52 00 13 40 00 70")  # $70(a1) = $70(a5) + 1
    # Native Black Dragon (SUB_11) uses $48(a1) 10-bit heading angle instead of linear vx!
    a.emit(0x0CA9, 0x0001, 0x3BB6, 0x0000)
    a.bne("frs_lin_vel")
    a.emit(0x0669, 0x0200, 0x0048)      # addi.w #$200, $48(a1) (180-degree turnaround!)
    a.emit(0x0269, 0x03FF, 0x0048)      # andi.w #$3FF, $48(a1)
    a.clr_b_a1(0x71)                    # break enemy D-pad steer hold on reflect frame
    a.bra("frs_after_vel")

    a.label("frs_lin_vel")
    a.emit_hex("20 29 00 10 44 80")     # d0 = -$10(a1)
    a.emit_hex("32 05 02 41 00 03")     # d1 = d5 & 3
    a.beq("frs_spd_store")
    a.emit_hex("0C 41 00 01")
    a.bne("frs_spd_15")
    a.emit_hex("22 00 E4 81 D0 81")     # 1.25x
    a.bra("frs_spd_store")
    a.label("frs_spd_15")
    a.emit_hex("0C 41 00 02")
    a.bne("frs_spd_20")
    a.emit_hex("22 00 E2 81 D0 81")     # 1.5x
    a.bra("frs_spd_store")
    a.label("frs_spd_20")
    a.emit_hex("D0 80")                 # 2.0x
    a.label("frs_spd_store")
    a.emit_hex("23 40 00 10")           # $10(a1) = d0

    a.emit_hex("08 05 00 02")           # btst #2, d5 (negate_vy)
    a.beq("frs_no_nvy")
    a.emit_hex("44 A9 00 14")           # neg.l $14(a1)
    a.label("frs_no_nvy")

    a.emit_hex("0A 29 00 01 00 61")     # eori.b #1, $61(a1)
    a.label("frs_after_vel")
    a.move_l_imm_a1(0xFFFFFFFF, 0x94)   # reset hit-target mask
    a.clr_b_a1(0x89)                    # clear projectile hit flags
    a.emit_hex("08 AD 00 02 00 89")     # bclr.b #2, $89(a5) (protect caster)

    a.emit_hex("4A 46")                 # tst.w d6 (sp_gain)
    a.ble("frs_no_sp")
    a.emit_hex("30 2D 00 B8 D0 46")     # d0 = $B8(a5) + sp_gain
    a.emit(0x0C40, 0x00DF)
    a.ble("frs_sp_ok")
    a.emit(0x303C, 0x00DF)
    a.label("frs_sp_ok")
    a.emit_hex("3B 40 00 B8")
    a.label("frs_no_sp")

    a.emit_hex("4A 47")                 # tst.w d7 (set_flag_bit >= 0?)
    a.bmi("frs_no_flg")
    a.emit_hex("30 07")                 # move.w d7, d0
    a.emit_hex("01 ED 00 4D")           # bset.b d0, $4D(a5)
    a.label("frs_no_flg")

    a.emit_hex("08 05 00 03")           # btst #3, d5 (flash)
    a.beq("frs_s_next")
    a.movem_save(0xFFFE)                # save d0-d7, a0-a6
    a.emit_hex("3A 29 00 40")           # move.w $40(a1), d5
    a.emit_hex("3C 29 00 44")           # move.w $44(a1), d6
    a.jsr_abs(FN_FX_HIT_SPARK)
    a.movem_rest(0x7FFF)                # restore d0-d7, a0-a6

    a.label("frs_s_next")
    a.emit_hex("D3 FC 00 00 01 00")
    a.emit_hex("53 97")                 # subq.l #1, (sp)
    a.bge("frs_s_loop")
    a.emit_hex("58 8F")                 # addq.l #4, sp

    a.emit_hex("D1 FC 00 00 04 00")
    a.emit_hex("53 97")
    a.bge("frs_f_loop")
    a.emit_hex("58 8F")

    # Also scan 16-slot global dynamic pool ($FF9400..$FF9BFF) for reflectable Homing Black Dragons ("DRAG")!
    a.movea_l_imm(1, 0x00FF9400)
    a.emit_hex("2F 3C 00 00 00 0F")     # move.l #15, -(sp)
    a.label("frs_d_loop")
    a.emit_hex("4A 69 00 04")           # tst.w $4(a1)
    a.beq("frs_d_next")
    a.emit(0x0CA9, 0x4452, 0x4147, 0x0068)  # cmpi.l #"DRAG", $68(a1)
    a.bne("frs_d_next")
    a.emit_hex("10 2D 00 6E")           # d0 = caster team
    a.emit_hex("B0 29 00 58")           # cmp.b dragon.$58, d0
    a.beq("frs_d_next")
    a.emit_hex("30 2D 00 9C")           # d0 = caster lane
    a.emit_hex("B0 69 00 4C")           # cmp.w dragon.$4C, d0
    a.bne("frs_d_next")
    a.emit_hex("30 29 00 40 90 6D 00 40")
    a.cmpi_b_a5(0, 0x61)
    a.beq("frs_ddx_ok")
    a.emit_hex("44 40")
    a.label("frs_ddx_ok")
    a.emit_hex("B0 42")
    a.bgt("frs_d_next")
    a.emit_hex("32 03 44 41 B0 41")
    a.blt("frs_d_next")
    a.emit_hex("30 29 00 44 32 2D 00 44")
    a.emit(0x0441, 0x0018)
    a.emit_hex("90 41")
    a.bge("frs_ddy_ok")
    a.emit_hex("44 40")
    a.label("frs_ddy_ok")
    a.emit_hex("B0 44")
    a.bgt("frs_d_next")
    # Reflect homing Black Dragon right back onto its caster!
    a.emit_hex("13 6D 00 6E 00 58")     # dragon.$58 (team) = caster.$6E
    a.emit(0x0669, 0x0200, 0x0010)      # dragon heading += 512 (180 deg!)
    a.emit(0x0269, 0x03FF, 0x0010)
    a.move_w_imm_a1(8, 0x12)            # short curve then immediate homing lock back at enemy!
    a.move_w_imm_a1(10, 0x14)           # fresh hunt age
    a.emit_hex("08 AD 00 02 00 89")     # protect caster
    a.emit_hex("4A 46")
    a.ble("frs_d_nosp")
    a.emit_hex("30 2D 00 B8 D0 46")
    a.emit(0x0C40, 0x00DF)
    a.ble("frs_d_spok")
    a.emit(0x303C, 0x00DF)
    a.label("frs_d_spok")
    a.emit_hex("3B 40 00 B8")
    a.label("frs_d_nosp")
    a.emit_hex("4A 47")
    a.bmi("frs_d_noflg")
    a.emit_hex("30 07 01 ED 00 4D")
    a.label("frs_d_noflg")
    a.emit_hex("08 05 00 03")
    a.beq("frs_d_next")
    a.movem_save(0xFFFE)
    a.emit_hex("3A 29 00 40 3C 29 00 44")
    a.jsr_abs(FN_FX_HIT_SPARK)
    a.movem_rest(0x7FFF)
    a.label("frs_d_next")
    a.emit_hex("D3 FC 00 00 00 80")     # a1 += 0x80
    a.emit_hex("53 97")
    a.bge("frs_d_loop")
    a.emit_hex("58 8F")

    a.movem_rest(0x0FFF)
    a.rts()

    if _skills_use_advanced_bolt(skills):
        _emit_steerable_bolt_helpers(a, emit_aura=_skills_use_self_absorb(skills))

    if _skills_use_detonate_stakes(skills):
        _emit_detonate_stakes_helper(a)

    if _skills_use_overcharge(skills):
        emit_overcharge_spirit_gun_helpers(a)

    if _skills_use_nine_dragons(skills):
        emit_nine_dragons_helpers(a)


def _emit_steerable_bolt_helpers(a: Any, *, emit_aura: bool = False) -> None:
    """Emit `sub_obj_forge_steerable` (+ optional `sub_obj_forge_aura`) for Treasure-grade:
      - Player D-pad steering (`steer_mode="vertical"|"4way"` — Hiei Black Dragon / Sensui Sacred Sphere tier)
      - Multi-hit interval reset (`multi_hit_interval`, `$A3(a5)` / `$AC(a5)`)
      - Finite lifetime (`lifetime`, `$A2(a5)`) & trail sparks (`trail_spark`, `$A0 bit 2`)
      - Owner self-absorption (`self_absorb`, `$A0 bit 3`) -> transforms into persistent 240f `sub_obj_forge_aura`
        (+36 HP, +60 SP, Super Armor `$64 bit 4`, live 2x ATK `$65 <<= 1`, crackling aura particles!)
      - Self-interactive kickable/slash-launchable field objects (`kickable`, `$A0 bit 4` — Sensui Red Sphere tier
        with 3-angle `↑/N/↓` launch, `+12 SP`, spark + `$79` SFX + camera shake!)
    """
    # =========================================================================
    # A. sub_obj_forge_steerable
    #    Scratch layout ($A0..$B3, 100% untouched by ROM engine routines):
    #      $A0.b : ext_flags (b0=steer_v, b1=steer_4way, b2=trail_spark, b3=self_absorb, b4=kickable)
    #      $A1.b : elapsed frames (0..255 saturating)
    #      $A2.b : lifetime frames (0=unlimited)
    #      $A3.b : multi_hit_interval (0=off)
    #      $A4.l : steer_accel OR kick_vx (16.16)
    #      $A8.l : max_speed (16.16)
    #      $AC.b : multi_hit_timer
    #      $AD.b : spawner_anim ($5F of owner at spawn)
    #      $AE.b : stake_tag (0x53 'S' while live kickable/detonatable stake)
    #      $B0.l : homing_y accel (16.16)
    # =========================================================================
    a.label("sub_obj_forge_steerable")
    a.emit_hex("4A 38 F5 50")           # tst.b $f550.w
    a.bmi("fgst_draw")
    a.emit_hex("4A 38 F5 5A")           # tst.b $f55a.w
    a.bne("fgst_draw")
    a.clr_b_a5(0x6A)
    a.jsr_abs(FN_FX_ANIM_TICK)

    a.cmpi_b_a5(1, 0x60)
    a.bne("fgst_no_end")
    a.btst_b_a5(2, 0x4B)                # bit 2 = die_on_anim_end
    a.bne("fgst_kill")
    a.clr_b_a5(0x60)
    a.clr_b_a5(0x59)
    a.label("fgst_no_end")

    # Saturating elapsed counter ($A1) + lifetime check ($A2)
    a.cmpi_b_a5(0xFF, 0xA1)
    a.beq("fgst_el_cap")
    a.emit_hex("52 2D 00 A1")           # addq.b #1, $A1(a5)
    a.label("fgst_el_cap")
    a.emit_hex("4A 2D 00 A2")           # tst.b $A2(a5) (lifetime)
    a.beq("fgst_no_life")
    a.emit_hex("10 2D 00 A1")           # move.b $A1(a5), d0
    a.emit_hex("B0 2D 00 A2")           # cmp.b $A2(a5), d0
    a.bcs("fgst_no_life")               # elapsed < lifetime -> alive!
    a.btst_b_a5(3, 0x4B)                # burst_on_hit -> flashy finish burst!
    a.beq("fgst_kill")
    a.jmp_lbl("sub_obj_impact")
    a.label("fgst_no_life")

    # Multi-hit target mask periodic reset ($A3 interval, $AC countdown)
    a.emit_hex("4A 2D 00 A3")           # tst.b $A3(a5)
    a.beq("fgst_no_mhit")
    a.emit_hex("53 2D 00 AC")           # subq.b #1, $AC(a5)
    a.bgt("fgst_no_mhit")
    a.emit_hex("1B 6D 00 A3 00 AC")     # reload $AC = $A3
    a.move_l_imm_a5(0xFFFFFFFF, 0x94)   # reset hit-target mask
    a.clr_b_a5(0x89)
    a.label("fgst_no_mhit")

    # Non-pierce enemy hit check
    a.btst_b_a5(0, 0x4B)                # bit 0 = pierce
    a.bne("fgst_owner_ops")
    a.emit_hex("10 2D 00 89")           # move.b $89(a5), d0
    a.emit_hex("02 00 00 19")           # andi.b #$19, d0
    a.beq("fgst_owner_ops")
    a.btst_b_a5(3, 0x4B)
    a.beq("fgst_kill")
    a.jmp_lbl("sub_obj_impact")

    # Owner-coupled interactions (a2 = a5 & $FFFFFC00)
    a.label("fgst_owner_ops")
    a.movem_save(0xF020)                # save d0-d3, a2
    a.emit_hex("20 0D 02 80 FF FF FC 00 24 40")  # a2 = owner fighter
    a.emit_hex("4A 6A 00 04")           # tst.w $04(a2) (owner active?)
    a.beq("fgst_owner_done")

    # --- 1. Kickable / Slash-Launchable Stake ($A0 bit 4) ---
    a.btst_b_a5(4, 0xA0)
    a.beq("fgst_no_kick")
    a.cmpi_b_a5(8, 0xA1)                # grace age >= 8 frames
    a.bcs("fgst_no_kick")
    a.emit_hex("30 2D 00 9C B0 6A 00 9C")  # same lane?
    a.bne("fgst_no_kick")
    a.emit_hex("4A 2A 00 5F")           # tst.b $5F(a2): anim >= 128 (0x80..0xFF)?
    a._branch(0x6A00, "fgst_no_kick")   # bpl -> non-attack anim (< 128)
    a.emit_hex("4A 2A 00 59")           # tst.b $59(a2): require kf >= 1 (active swing, not kf 0 windup!)
    a.beq("fgst_no_kick")
    a.emit_hex("10 2A 00 5F B0 2D 00 AD")  # skip spawner's own anim!
    a.beq("fgst_no_kick")
    # Signed forward distance dx = proj.X - owner.X (flipped if owner faces left)
    a.emit_hex("30 2D 00 40 90 6A 00 40")
    a.emit_hex("4A 2A 00 61")
    a.beq("fgst_kdx_r")
    a.emit_hex("44 40")                 # neg.w d0
    a.label("fgst_kdx_r")
    a.emit(0x0C40, 0xFFF0)              # cmpi.w #-16, d0
    a.blt("fgst_no_kick")
    a.emit(0x0C40, 0x0048)              # cmpi.w #72, d0
    a.bgt("fgst_no_kick")
    # Vertical reach: |proj.Y - (owner.Y - 30)| <= 48
    a.emit_hex("30 2D 00 44 32 2A 00 44")
    a.emit(0x0441, 0x001E)              # owner.Y - 30
    a.emit_hex("90 41")
    a.bge("fgst_kdy_pos")
    a.emit_hex("44 40")
    a.label("fgst_kdy_pos")
    a.emit(0x0C40, 0x0030)              # <= 48px
    a.bgt("fgst_no_kick")

    # KICK TRIGGERED! Launch stake toward owner's facing with 3-angle D-pad aim!
    a.emit_hex("08 AD 00 04 00 A0")     # bclr #4, $A0(a5) (no longer stationary)
    a.clr_b_a5(0xAE)                    # clear stake tag
    a.clr_b_a5(0xA2)                    # clear stationary lifetime (flies across arena)
    a.emit_hex("08 ED 00 02 00 A0")     # bset #2, $A0(a5) (enable trail sparks!)
    a.emit_hex("1B 6A 00 61 00 61")     # proj.facing = owner.facing
    a.emit(0x026D, 0xF7FF, 0x0024)      # clear H-flip bit 11
    a.emit_hex("20 2D 00 A4")           # d0 = kick_vx (16.16)
    a.emit_hex("4A 2A 00 61")
    a.beq("fgst_kvx_r")
    a.emit_hex("44 80")                 # neg.l d0
    a.emit(0x006D, 0x0800, 0x0024)      # set H-flip bit 11
    a.label("fgst_kvx_r")
    a.emit_hex("2B 40 00 10")           # $10(a5) = vx
    # 3-angle aim: Up -> -3.0, Down -> +2.0, Neutral -> 0.0
    a.emit_hex("08 2A 00 00 00 71")     # btst #0, $71(a2) (Up)
    a.beq("fgst_k_ndn")
    a.move_l_imm_a5(_f1616(-3.0), 0x14)
    a.bra("fgst_k_fx")
    a.label("fgst_k_ndn")
    a.emit_hex("08 2A 00 01 00 71")     # btst #1, $71(a2) (Down)
    a.beq("fgst_k_neu")
    a.move_l_imm_a5(_f1616(2.0), 0x14)
    a.bra("fgst_k_fx")
    a.label("fgst_k_neu")
    a.clr_l_a5(0x14)
    a.label("fgst_k_fx")
    a.move_l_imm_a5(0xFFFFFFFF, 0x94)   # fresh hit mask
    a.clr_b_a5(0x89)
    # Reward owner +12 SP (clamped <= 223)
    a.emit_hex("30 2A 00 B8")
    a.emit(0x0640, 12)
    a.emit(0x0C40, 0x00DF)
    a.ble("fgst_ksp_ok")
    a.emit(0x303C, 0x00DF)
    a.label("fgst_ksp_ok")
    a.emit_hex("35 40 00 B8")
    # Camera shake (6f, 0x100) + explosion SFX $79 + hit spark
    a.emit(0x0C78, 6, 0xF568)
    a.bgt("fgst_kshk_ok")
    a.emit(0x31FC, 6, 0xF568)
    a.emit(0x31FC, 0x0100, 0xF56A)
    a.label("fgst_kshk_ok")
    a.movem_save(0xFFFE)
    a.emit(0x7000 | BODY_BOMB_BLAST_SFX)
    a.jsr_abs(FN_QUEUE_BATTLE_SFX)
    a.emit_hex("3A 2D 00 40 3C 2D 00 44")
    a.jsr_abs(FN_FX_HIT_SPARK)
    a.movem_rest(0x7FFF)
    a.label("fgst_no_kick")

    # --- 2. Player D-pad Steering ($A0 bit 0 = vertical, bit 1 = 4way) ---
    a.emit_hex("10 2D 00 A0 02 00 00 03")  # (ext_flags & 3) != 0?
    a.beq("fgst_no_steer")
    a.emit_hex("22 2D 00 A4")           # d1 = steer_accel
    a.emit_hex("24 2D 00 A8")           # d2 = +max_speed
    a.emit_hex("26 02 44 83")           # d3 = -max_speed
    # Y-axis (Up = bit 0, Down = bit 1)
    a.emit_hex("08 2A 00 00 00 71")
    a.beq("fgst_st_dn")
    a.emit_hex("93 AD 00 14")           # vy -= accel
    a.emit_hex("20 2D 00 14 B0 83")     # cmp.l -max, vy
    a.bge("fgst_st_dn")
    a.emit_hex("2B 43 00 14")           # clamp vy = -max
    a.label("fgst_st_dn")
    a.emit_hex("08 2A 00 01 00 71")
    a.beq("fgst_st_x")
    a.emit_hex("D3 AD 00 14")           # vy += accel
    a.emit_hex("20 2D 00 14 B0 82")     # cmp.l +max, vy
    a.ble("fgst_st_x")
    a.emit_hex("2B 42 00 14")           # clamp vy = +max
    # X-axis (only if 4way = bit 1 of $A0)
    a.label("fgst_st_x")
    a.btst_b_a5(1, 0xA0)
    a.beq("fgst_no_steer")
    a.emit_hex("08 2A 00 02 00 71")     # Left held?
    a.beq("fgst_st_r")
    a.emit_hex("93 AD 00 10")           # vx -= accel
    a.emit_hex("20 2D 00 10 B0 83")
    a.bge("fgst_st_r")
    a.emit_hex("2B 43 00 10")
    a.label("fgst_st_r")
    a.emit_hex("08 2A 00 03 00 71")     # Right held?
    a.beq("fgst_st_face")
    a.emit_hex("D3 AD 00 10")           # vx += accel
    a.emit_hex("20 2D 00 10 B0 82")
    a.ble("fgst_st_face")
    a.emit_hex("2B 42 00 10")
    a.label("fgst_st_face")
    # Keep sprite facing aligned with horizontal flight velocity!
    a.emit_hex("4A AD 00 10")
    a.beq("fgst_no_steer")
    a.bmi("fgst_st_fl")
    a.clr_b_a5(0x61)
    a.emit(0x026D, 0xF7FF, 0x0024)
    a.bra("fgst_no_steer")
    a.label("fgst_st_fl")
    a.move_b_imm_a5(1, 0x61)
    a.emit(0x006D, 0x0800, 0x0024)
    a.label("fgst_no_steer")

    # --- 3. Self-Absorb ($A0 bit 3 -> transforms into 240f Awakening Aura!) ---
    if emit_aura:
        a.btst_b_a5(3, 0xA0)
        a.beq("fgst_owner_done")
        a.cmpi_b_a5(22, 0xA1)           # must fly at least 22 frames before absorbable
        a.bcs("fgst_owner_done")
        a.emit_hex("4A 6A 00 78")       # owner HP > 0?
        a.ble("fgst_owner_done")
        a.emit_hex("30 2D 00 9C B0 6A 00 9C")  # same lane?
        a.bne("fgst_owner_done")
        # |proj.X - owner.X| <= 28
        a.emit_hex("30 2D 00 40 90 6A 00 40")
        a.bge("fgst_adx_p")
        a.emit_hex("44 40")
        a.label("fgst_adx_p")
        a.emit(0x0C40, 28)
        a.bgt("fgst_owner_done")
        # |proj.Y - (owner.Y - 28)| <= 36
        a.emit_hex("30 2D 00 44 32 2A 00 44")
        a.emit(0x0441, 28)
        a.emit_hex("90 41")
        a.bge("fgst_ady_p")
        a.emit_hex("44 40")
        a.label("fgst_ady_p")
        a.emit(0x0C40, 36)
        a.bgt("fgst_owner_done")

        # ABSORB! Heal +36 HP, +60 SP, Super Armor, shake, burst SFX/particles, morph into sub_obj_forge_aura!
        a.emit_hex("30 2A 00 78")
        a.emit(0x0640, 36)
        a.emit(0x0C40, 0x00DF)
        a.ble("fgst_ahp_ok")
        a.emit(0x303C, 0x00DF)
        a.label("fgst_ahp_ok")
        a.emit_hex("35 40 00 78 35 40 00 7A")
        a.emit_hex("30 2A 00 B8")
        a.emit(0x0640, 60)
        a.emit(0x0C40, 0x00DF)
        a.ble("fgst_asp_ok")
        a.emit(0x303C, 0x00DF)
        a.label("fgst_asp_ok")
        a.emit_hex("35 40 00 B8")
        a.emit_hex("08 EA 00 04 00 64") # bset #4, $64(a2) (Super Armor!)
        a.emit(0x31FC, 14, 0xF568)      # dramatic camera shake
        a.emit(0x31FC, 0x0180, 0xF56A)
        a.movem_save(0xFFFE)
        a.emit(0x7000 | BODY_BOMB_BLAST_SFX)
        a.jsr_abs(FN_QUEUE_BATTLE_SFX)
        a.movem_rest(0x7FFF)
        a.movem_save(0xFFFE)
        a.emit_hex("3A 2A 00 40 3C 2A 00 44")
        a.emit(0x0446, 32)
        a.jsr_abs(FN_FX_HIT_SPARK)
        a.movem_rest(0x7FFF)
        a.movem_save(0xFFFE)
        a.emit_hex("2A 4A")             # a5 = a2 (owner) for FN_FX_BLACK_FLAME
        a.jsr_abs(FN_FX_BLACK_FLAME)
        a.movem_rest(0x7FFF)
        # Morph this sub-object slot into persistent 240-frame Awakening Aura!
        a.move_l_lbl_to_d("sub_obj_forge_aura", 0)
        a.emit_hex("2B 40 00 00")
        a.move_w_imm_a5(240, 0x48)      # 240 frames = 4.0 seconds
        a.clr_b_a5(0x4F)
        a.movem_rest(0x040F)            # balanced restore of d0-d3, a2 before jumping!
        a.jmp_lbl("sub_obj_forge_aura")

    a.label("fgst_owner_done")
    a.movem_rest(0x040F)                # restore d0-d3, a2

    # --- 4. Trail Spark ($A0 bit 2: every 8 frames) ---
    a.btst_b_a5(2, 0xA0)
    a.beq("fgst_no_tspk")
    a.emit_hex("10 2D 00 A1 02 00 00 07")
    a.bne("fgst_no_tspk")
    a.movem_save(0xFFFE)
    a.emit_hex("3A 2D 00 40 3C 2D 00 44")
    a.jsr_abs(FN_FX_HIT_SPARK)
    a.movem_rest(0x7FFF)
    a.label("fgst_no_tspk")

    # --- 5. Gravity & Homing Y ---
    a.emit_hex("20 2D 00 4C")
    a.beq("fgst_no_grav")
    a.emit_hex("D1 AD 00 14")
    a.label("fgst_no_grav")

    a.btst_b_a5(1, 0x4B)                # homing_y
    a.beq("fgst_no_hom")
    a.movem_save(0xC020)
    a.bsr("find_enemy")
    a.emit_hex("20 0A")
    a.beq("fgst_hom_done")
    a.emit_hex("30 2A 00 44")
    a.emit(0x0440, 0x001C)
    a.emit_hex("22 2D 00 B0")
    a.emit_hex("B0 6D 00 44")
    a.beq("fgst_hom_done")
    a.bgt("fgst_hom_dn")
    a.emit_hex("93 AD 00 14")
    a.bra("fgst_hom_done")
    a.label("fgst_hom_dn")
    a.emit_hex("D3 AD 00 14")
    a.label("fgst_hom_done")
    a.movem_rest(0x0403)
    a.label("fgst_no_hom")

    # --- 6. Position integration & bounds ---
    a.emit_hex("20 2D 00 10 D1 AD 00 40")
    a.emit_hex("20 2D 00 14 D1 AD 00 44")

    a.btst_b_a5(1, 0xA0)                # 4way steerable summons stay safely clamped inside arena!
    a.beq("fgst_std_bounds")
    # Clamp Y to [$9C - 136 .. $9C - 16]
    a.emit_hex("30 2D 00 9C")
    a.emit(0x0440, 16)
    a.emit_hex("B0 6D 00 44")           # ($9C-16) - Y
    a.bge("fgst_4y_hi")
    a.emit_hex("3B 40 00 44")
    a.clr_w_a5(0x46)
    a.clr_l_a5(0x14)
    a.label("fgst_4y_hi")
    a.emit_hex("30 2D 00 9C")
    a.emit(0x0440, 136)
    a.emit_hex("B0 6D 00 44")           # ($9C-136) - Y
    a.ble("fgst_4x_lo")
    a.emit_hex("3B 40 00 44")
    a.clr_w_a5(0x46)
    a.clr_l_a5(0x14)
    a.label("fgst_4x_lo")
    a.emit_hex("30 2D 00 40")
    a.emit_hex("32 38 A0 10")
    a.emit(0x0641, 18)
    a.emit_hex("B0 41")
    a.bge("fgst_4x_hi")
    a.emit_hex("3B 41 00 40")
    a.clr_w_a5(0x42)
    a.clr_l_a5(0x10)
    a.label("fgst_4x_hi")
    a.emit_hex("30 2D 00 40")
    a.emit_hex("32 38 A0 12")
    a.emit(0x0441, 18)
    a.emit_hex("B0 41")
    a.ble("fgst_draw")
    a.emit_hex("3B 41 00 40")
    a.clr_w_a5(0x42)
    a.clr_l_a5(0x10)
    a.bra("fgst_draw")

    a.label("fgst_std_bounds")
    a.emit_hex("4A AD 00 14")
    a.ble("fgst_chk_x")
    a.emit_hex("30 2D 00 9C B0 6D 00 44")
    a.bgt("fgst_chk_x")
    a.btst_b_a5(4, 0x4B)
    a.beq("fgst_kill")
    a.jmp_lbl("diag_ground_splash")

    a.label("fgst_chk_x")
    a.emit_hex("30 2D 00 40")
    a.emit_hex("32 38 A0 12")
    a.emit(0x0641, 0x0028)
    a.emit_hex("B0 41")
    a.bgt("fgst_kill")
    a.emit_hex("32 38 A0 10")
    a.emit(0x0441, 0x0028)
    a.emit_hex("B0 41")
    a.blt("fgst_kill")

    a.label("fgst_draw")
    a.jsr_abs(FN_DRAW_SPRITE)
    a.jsr_abs(FN_CHECK_COLLIDE)
    a.jmp_abs(FN_OBJ_RENDER_RET)

    a.label("fgst_kill")
    a.jmp_abs(FN_OBJ_DESTROY)

    # =========================================================================
    # B. sub_obj_forge_aura (Persistent Awakening Aura: 2x ATK + Super Armor + FX)
    #    Modeled directly after Hiei's SUB_12 (0x013FC8) — zero sprite tile usage!
    # =========================================================================
    if emit_aura:
        a.label("sub_obj_forge_aura")
        a.emit_hex("4A 38 F5 50")
        a.bmi("fga_ret")
        a.emit_hex("4A 38 F5 5A")
        a.bne("fga_ret")
        a.movem_save(0xC020)            # save d0, d1, a2
        a.emit_hex("20 0D 02 80 FF FF FC 00 24 40")  # a2 = owner fighter
        a.emit_hex("4A 6A 00 04")
        a.beq("fga_expire")
        a.emit_hex("4A 6A 00 78")
        a.ble("fga_expire")
        a.emit_hex("4A 6D 00 48")       # aura timer > 0?
        a.ble("fga_expire")
        a.emit_hex("53 6D 00 48")       # timer--
        # Super armor + live 2x ATK doubling right after owner's FN_DRAW_SPRITE!
        a.emit_hex("08 EA 00 04 00 64") # bset #4, $64(a2)
        a.emit_hex("10 2A 00 65")       # d0 = owner frame damage
        a.beq("fga_no_dbl")
        a.emit(0x0C00, 60)              # prevent overflow if >= 60
        a.bcc("fga_no_dbl")
        a.emit_hex("E3 08 15 40 00 65") # lsl.b #1, d0; move.b d0, $65(a2)
        a.label("fga_no_dbl")
        # Periodic crackling aura FX every 12 frames
        a.emit_hex("52 2D 00 4F")
        a.emit_hex("10 2D 00 4F 02 00 00 0F")
        a.bne("fga_done")
        a.movem_save(0xFFFE)
        a.emit_hex("2A 4A")
        a.jsr_abs(FN_FX_BLACK_FLAME)
        a.movem_rest(0x7FFF)
        a.movem_save(0xFFFE)
        a.emit_hex("3A 2A 00 40 3C 2A 00 44")
        a.emit(0x0446, 30)
        a.jsr_abs(FN_FX_HIT_SPARK)
        a.movem_rest(0x7FFF)
        a.label("fga_done")
        a.movem_rest(0x0403)
        a.label("fga_ret")
        a.rts()

        a.label("fga_expire")
        a.emit_hex("08 AA 00 04 00 64") # bclr #4, $64(a2) (cleanly remove super armor)
        a.movem_rest(0x0403)
        a.jmp_abs(FN_OBJ_DESTROY)


def _emit_detonate_stakes_helper(a: Any) -> None:
    """Emit `forge_detonate_stakes` — scans owner's 3 sub-object slots (+$100/+$200/+$300)
    and chain-detonates every active `kickable` stake (`$AE == 0x53`).

    Inputs:
      d2.w : fx_mode (0=sky_pillar, 1=impact_burst, 2=homing_bolt)
      d3.w : blast_anim_id (FX_ANIM_SKILL_BASE + slot_idx)
      d4.l : launch_vx (16.16, mode 2)
      d5.l : homing_y (16.16, mode 2)
      d6.w : (shake_frames << 8) | set_flag_or_0xFF
      d7.w : (sound_enabled << 15) | shake_amp
    """
    a.label("forge_detonate_stakes")
    a.movem_save(0xFFC0)                # save d0-d7, a0-a1
    a.emit_hex("22 4D D3 FC 00 00 01 00")  # a1 = a5 + $100
    a.emit_hex("70 00")                 # d0.w = detonated count
    a.emit_hex("2F 3C 00 00 00 02")     # loop counter 2..0 on stack
    a.label("fds_loop")
    a.emit_hex("4A 69 00 04")           # active?
    a.beq("fds_next")
    a.emit_hex("0C 29 00 53 00 AE")     # stake_tag == 'S' (0x53)?
    a.bne("fds_next")

    # Detonate this stake!
    a.emit_hex("52 40")                 # d0++ (detonated count)
    a.clr_b_a1(0xAE)
    a.emit_hex("08 A9 00 04 00 A0")     # bclr #4, $A0(a1)
    a.clr_b_a1(0xA2)                    # clear stationary lifetime
    a.move_l_imm_a1(0xFFFFFFFF, 0x94)   # fresh hit mask
    a.clr_b_a1(0x89)

    # Spawn hit spark at stake location
    a.movem_save(0xFFFE)
    a.emit_hex("3A 29 00 40 3C 29 00 44")
    a.emit(0x0446, 16)
    a.jsr_abs(FN_FX_HIT_SPARK)
    a.movem_rest(0x7FFF)

    a.emit(0x0C42, 2)                   # mode == 2 (homing_bolt)?
    a.beq("fds_mode_bolt")
    # Mode 0 (sky_pillar) or Mode 1 (impact_burst)
    a.clr_l_a1(0x10)
    a.clr_l_a1(0x14)
    a.emit(0x0C42, 1)                   # mode == 1?
    a.beq("fds_mode_burst")
    # Mode 0: sky_pillar centered at $9C - 30 using skill's own FX anim & hitbox!
    a.emit_hex("32 29 00 9C")
    a.emit(0x0441, 30)
    a.emit_hex("33 41 00 44")
    a.clr_w_a1(0x46)
    a.emit_hex("13 43 00 5F")           # $5F(a1) = d3.b (FX_ANIM_SKILL_BASE + slot_idx)
    a.bra("fds_to_once")
    a.label("fds_mode_burst")
    a.move_b_imm_a1(FX_ANIM_IMPACT_BURST, 0x5F)
    a.label("fds_to_once")
    a.clr_b_a1(0x59)
    a.move_b_imm_a1(0xFF, 0x5B)
    a.clr_b_a1(0x60)
    a.move_l_lbl_to_d("sub_obj_once_fx", 1)
    a.emit_hex("23 41 00 00")           # $00(a1) = sub_obj_once_fx
    a.bra("fds_next")

    a.label("fds_mode_bolt")
    a.emit_hex("13 6D 00 61 00 61")     # copy caster facing
    a.emit_hex("22 04")                 # d1 = launch_vx
    a.cmpi_b_a5(0, 0x61)
    a.beq("fds_mb_r")
    a.emit_hex("44 81")
    a.label("fds_mb_r")
    a.emit_hex("23 41 00 10")           # vx
    a.clr_l_a1(0x14)                    # vy = 0
    a.emit_hex("23 45 00 B0")           # homing_y accel
    a.emit_hex("08 E9 00 01 00 4B")     # bset #1, $4B(a1) (homing_y)
    a.emit_hex("08 E9 00 02 00 A0")     # bset #2, $A0(a1) (trail_spark)

    a.label("fds_next")
    a.emit_hex("D3 FC 00 00 01 00")     # a1 += $100
    a.emit_hex("53 97")                 # subq.l #1, (sp)
    a.bge("fds_loop")
    a.emit_hex("58 8F")                 # pop loop counter

    # If at least 1 stake detonated -> set_flag, SFX, camera shake!
    a.emit_hex("4A 40")
    a.beq("fds_done")
    a.emit_hex("32 06 02 41 00 FF")     # d1 = set_flag byte
    a.emit(0x0C41, 7)
    a.bgt("fds_no_flg")
    a.emit_hex("03 ED 00 4D")           # bset.b d1, $4D(a5)
    a.label("fds_no_flg")
    # Camera shake
    a.emit_hex("32 06 E0 49")           # d1 = shake_frames (d6 >> 8)
    a.beq("fds_no_shk")
    a.emit_hex("B2 78 F5 68")           # cmp.w $F568, d1
    a.ble("fds_no_shk")
    a.emit_hex("31 C1 F5 68")           # move.w d1, $F568.w
    a.emit_hex("32 07 02 41 7F FF")     # d1 = shake_amp
    a.emit_hex("31 C1 F5 6A")           # move.w d1, $F56A.w
    a.label("fds_no_shk")
    # Explosion SFX if bit 15 of d7 set
    a.emit_hex("4A 47")
    a._branch(0x6A00, "fds_done")       # bpl -> no sound
    a.movem_save(0xFFFE)
    a.emit(0x7000 | BODY_BOMB_BLAST_SFX)
    a.jsr_abs(FN_QUEUE_BATTLE_SFX)
    a.movem_rest(0x7FFF)

    a.label("fds_done")
    a.movem_rest(0x03FF)                # restore d0-d7, a0-a1
    a.rts()


def emit_custom_script_handler(
    a: Any,
    slot_idx: int,
    sk: dict[str, Any],
    *,
    is_air: bool,
    exit_lbl: str,
    voice_codes: list[int] | None = None,
) -> None:
    """Compile one `behavior == 'custom_script'` skill into native 68000 machine code!"""
    script = validate_and_normalize_skill_script(sk.get("script"))
    uid = f"fg{slot_idx}"
    fx_anim = FX_ANIM_SKILL_BASE + slot_idx
    fx_key = sk.get("fx_sprite", "proj_orb")
    spec = FX_SPEC_BY_KEY.get(fx_key, FX_SPEC_BY_KEY["proj_orb"])
    vhi = 0x0040 if ((spec["w"] // 8) * (spec["h"] // 8)) > 16 else 0x0070

    # Auto-reset scratch bytes ($4D flags, $4E auto-slot cursor, $4F elapsed ticks) on kf==0 && tick==0!
    a.cmpi_b_a5(0, 0x59)
    a.bne(f"{uid}_not_init")
    a.cmpi_b_a5(0, 0x5B)
    a.bne(f"{uid}_not_init")
    a.clr_b_a5(0x4D)
    a.clr_b_a5(0x4E)
    a.clr_b_a5(0x4F)
    a.label(f"{uid}_not_init")

    # Emit each rule sequentially (each rule jumps to next rule label if its `when` gate does not match)
    for ri, rule in enumerate(script["rules"]):
        r_lbl = f"{uid}_r{ri}"
        n_lbl = f"{uid}_r{ri + 1}"
        when = rule["when"]
        wtype = when["type"]
        once_flg = when.get("once_flag")

        a.label(r_lbl)
        if once_flg is not None:
            a.btst_b_a5(once_flg, 0x4D)
            a.bne(n_lbl)

        # --- Condition gate ---
        if wtype == "on_enter":
            a.cmpi_b_a5(0, 0x59)
            a.bne(n_lbl)
            a.cmpi_b_a5(0, 0x5B)
            a.bne(n_lbl)
        elif wtype == "at_kf":
            a.cmpi_b_a5(when["kf"], 0x59)
            a.bne(n_lbl)
            a.cmpi_b_a5(when["tick"], 0x5B)
            a.bne(n_lbl)
        elif wtype == "kf_range":
            a.emit_hex("10 2D 00 59")   # move.b $59(a5), d0
            if when["min_kf"] > 0:
                a.emit(0x0C00, when["min_kf"] & 0xFF)
                a.blt(n_lbl)
            a.emit(0x0C00, when["max_kf"] & 0xFF)
            a.bgt(n_lbl)
            ev = when.get("every_n", 1)
            if ev > 1:
                # Check ($4F % ev) == 0 via divu.w #ev, d0; swap d0; tst.w d0
                a.emit_hex("70 00 10 2D 00 4F")
                a.emit(0x80FC, ev & 0xFFFF)  # divu.w #ev, d0
                a.emit_hex("48 40 4A 40")    # swap d0; tst.w d0
                a.bne(n_lbl)
        elif wtype == "on_hit_confirm":
            a.btst_b_a5(0, 0x89)
            a.beq(n_lbl)
        elif wtype == "on_clean_hit":
            a.cmpi_b_a5(when["kf"], 0x59)
            a.bne(n_lbl)
            # A fresh active frame resets $94. Real collision consumes the
            # defender bit; defender animation 32..43 distinguishes hurt from
            # guard (44/45), including hits that paused this fighter's handler.
            a.movem_save(0xE020)
            a.emit_hex("24 7C 00 FF 84 00 74 03")  # a2=first actor, d2=DBF counter
            a.label(f"{r_lbl}_scan")
            a.emit_hex("B5 CD")
            a.beq(f"{r_lbl}_skip")
            a.emit_hex("4A 6A 00 04")
            a.beq(f"{r_lbl}_skip")
            a.emit_hex("10 2D 00 6E B0 2A 00 6E")
            a.beq(f"{r_lbl}_skip")
            a.emit_hex("30 2D 00 9C B0 6A 00 9C")
            a.bne(f"{r_lbl}_skip")
            a.emit_hex("0C 2A 00 04 00 5D")
            if when.get("include_launch"):
                a.beq(f"{r_lbl}_hurt_animation")
                a.emit_hex("0C 2A 00 05 00 5D")
            a.bne(f"{r_lbl}_skip")
            if when.get("include_launch"):
                a.label(f"{r_lbl}_hurt_animation")
            a.emit_hex("0C 2A 00 20 00 5F")
            a.blt(f"{r_lbl}_skip")
            a.emit_hex("0C 2A 00 2B 00 5F")
            a.bgt(f"{r_lbl}_skip")
            a.emit_hex("70 00 10 2A 00 70 22 2D 00 94 01 01")
            a.beq(f"{r_lbl}_confirmed")
            a.label(f"{r_lbl}_skip")
            a.emit_hex("D5 FC 00 00 04 00")
            a._branch(0x51CA, f"{r_lbl}_scan")
            a.movem_rest(0x0407)
            a.bra(n_lbl)
            a.label(f"{r_lbl}_confirmed")
            a.movem_rest(0x0407)
        elif wtype == "on_guard_or_hit":
            a.emit_hex("10 2D 00 89 02 00 00 09")  # bit 0 | bit 3
            a.beq(n_lbl)
        elif wtype == "on_got_hit":
            a.btst_b_a5(2, 0x89)
            a.beq(n_lbl)
        elif wtype == "on_button_press":
            mask = {"B": 0x10, "C": 0x20, "A": 0x40, "A_OR_B": 0x50, "ANY": 0x70}[when["buttons"]]
            a.emit_hex("10 2D 00 72")
            a.emit(0x0200, mask)        # andi.b #mask, d0
            a.beq(n_lbl)
        elif wtype == "on_dir_held":
            dr = when["dir"]
            if dr in ("U", "D", "L", "R"):
                bit = {"U": 0, "D": 1, "L": 2, "R": 3}[dr]
                a.btst_b_a5(bit, 0x71)
                a.beq(n_lbl)
            else:
                # Facing-aware Forward (F) / Back (B): facing==0(right) -> R=bit3, L=bit2; facing==1(left) -> swapped
                a.cmpi_b_a5(0, 0x61)
                a.beq(f"{r_lbl}_dr")
                a.btst_b_a5(2 if dr == "F" else 3, 0x71)
                a.beq(n_lbl)
                a.bra(f"{r_lbl}_dok")
                a.label(f"{r_lbl}_dr")
                a.btst_b_a5(3 if dr == "F" else 2, 0x71)
                a.beq(n_lbl)
                a.label(f"{r_lbl}_dok")
        elif wtype == "on_flag":
            a.btst_b_a5(when["flag"], 0x4D)
            if when["value"] == 1:
                a.beq(n_lbl)
            else:
                a.bne(n_lbl)

        if once_flg is not None:
            a.emit(0x08ED, once_flg & 0xFF, 0x004D)  # bset.b #once_flg, $4D(a5)

        # --- Actions ---
        for ai, act in enumerate(rule["actions"]):
            auid = f"{r_lbl}_a{ai}"
            op = act["op"]

            if op == "reflect_projectiles":
                boost_code = {"1.0x": 0, "1.25x": 1, "1.5x": 2, "2.0x": 3}[act["speed_boost"]]
                flgs = boost_code | (0x04 if act["negate_vy"] else 0) | (0x08 if act["flash"] else 0)
                sflg = act.get("set_flag")
                a.movem_save(0x3F00)    # save d2-d7
                a.move_w_imm_d(act["front_range"], 2)
                a.move_w_imm_d(act["back_range"], 3)
                a.move_w_imm_d(act["range_y"], 4)
                a.move_w_imm_d(flgs, 5)
                a.move_w_imm_d(act["sp_gain"], 6)
                a.move_w_imm_d(sflg if sflg is not None else 0xFFFF, 7)
                a.bsr("forge_reflect_scan")
                a.movem_rest(0x00FC)    # restore d2-d7

            elif op == "spawn_projectile":
                adv = _is_advanced_projectile(act)
                a.movem_save(0xFFE0)    # save d0-d7, a0-a2
                # Compute slot offset & disjoint VRAM offset into d0.l = (slot_vhi << 16) | slot_off
                if (act.get("finisher") or (act.get("steer_mode") == "4way" and act["slot"] == 3)) and slot_idx == 6:
                    # A large super runs on the full 0x40..0x7f FX page when in slot 3.
                    a.move_l_imm_d(0x00400300, 0)
                elif act["slot"] == "auto":
                    a.bsr("forge_pick_auto_slot")   # d0.l = 0x00400100 / 0x00580200 / 0x00700300
                else:
                    sl_num = int(act["slot"])
                    slot_off = sl_num * 0x0100
                    slot_vhi = {1: 0x0040, 2: 0x0058, 3: 0x0070}.get(sl_num, vhi)
                    a.move_l_imm_d((slot_vhi << 16) | slot_off, 0)
                a.emit_hex("34 2D 00 40")           # d2.w = caster X
                a.emit_hex("36 2D 00 44" if is_air else "36 2D 00 9C")  # d3.w = caster Y / ground Y
                dy = int(act["dy"])
                if dy < 0:
                    a.emit(0x0443, (-dy) & 0xFFFF)  # subi.w #-dy, d3
                elif dy > 0:
                    a.emit(0x0643, dy & 0xFFFF)     # addi.w #dy, d3
                a.move_l_imm_d(_f1616(act["vx"]), 4)
                a.move_l_imm_d(_f1616(act["vy"]), 5)
                dx = int(act["dx"])
                a.cmpi_b_a5(0, 0x61)
                a.beq(f"{auid}_r")
                a.emit_hex("44 84")                 # neg.l d4 (flip vx)
                if dx > 0:
                    a.emit(0x0442, dx & 0xFFFF)
                elif dx < 0:
                    a.emit(0x0642, (-dx) & 0xFFFF)
                a.bra(f"{auid}_go")
                a.label(f"{auid}_r")
                if dx > 0:
                    a.emit(0x0642, dx & 0xFFFF)
                elif dx < 0:
                    a.emit(0x0442, (-dx) & 0xFFFF)
                a.label(f"{auid}_go")
                if act.get("kickable") or act.get("steer_mode") == "4way":
                    # Clamp spawned X inside arena bounds (preserve d0.l slot info across clamp_x_d0!)
                    a.emit_hex("2F 00 30 02")       # move.l d0, -(sp); move.w d2, d0
                    a.bsr("clamp_x_d0")
                    a.emit_hex("34 00 20 1F")       # move.w d0, d2; move.l (sp)+, d0
                a.move_l_lbl_to_d("sub_obj_forge_steerable" if adv else "sub_obj_forge_bolt", 1)
                use_anim = act["rom_fx_anim"] if act["fx_source"] == "rom_native" else fx_anim
                if act.get("finisher") and slot_idx == 6:
                    use_anim = FX_ANIM_SUPER_FINISH
                a.emit_hex("7C 00 1C 2D 00 61 E1 4E")  # d6 = (facing << 8)
                arm_frames = int(act.get("arm_frames", 0))
                initial_anim = FX_ANIM_SIGIL if arm_frames else use_anim
                a.emit(0x0046, initial_anim & 0xFF)
                a.move_w_imm_d(arm_frames, 7)
                a.bsr("spawn_mod_obj")                 # returns a1 = spawned sub-obj!
                # Configure forge_bolt flags ($4A.w), gravity ($4C.l), homing ($B0.l)
                bflags = (
                    (1 if act["pierce"] else 0) | (2 if act["homing_y"] > 0 else 0)
                    | (4 if act["die_on_anim_end"] else 0) | (8 if act.get("burst_on_hit") else 0)
                    | (16 if act.get("burst_on_ground") else 0)
                )
                if bflags:
                    a.move_w_imm_a1(bflags, 0x4A)
                if arm_frames:
                    a.move_b_imm_a1(use_anim & 0xFF, 0x4A)
                if act["gravity"] != 0.0:
                    a.move_l_imm_a1(_f1616(act["gravity"]), 0x4C)
                if act["homing_y"] > 0.0:
                    a.move_l_imm_a1(_f1616(act["homing_y"]), 0xB0)
                if adv:
                    sm = act.get("steer_mode", "none")
                    ext_f = (
                        (0x01 if sm == "vertical" else 0)
                        | (0x02 if sm == "4way" else 0)
                        | (0x04 if act.get("trail_spark") else 0)
                        | (0x08 if act.get("self_absorb") else 0)
                        | (0x10 if act.get("kickable") else 0)
                    )
                    mhi = int(act.get("multi_hit_interval") or 0)
                    lft = int(act.get("lifetime") or 0)
                    a.move_w_imm_a1((ext_f << 8) | 0x00, 0xA0)   # $A0=ext_f, $A1=elapsed(0)
                    a.move_w_imm_a1((lft << 8) | mhi, 0xA2)      # $A2=lifetime, $A3=multi_hit_interval
                    if act.get("kickable"):
                        a.move_l_imm_a1(_f1616(act.get("kick_vx", 8.5)), 0xA4)
                        a.clr_l_a1(0xA8)
                    elif sm in ("vertical", "4way"):
                        a.move_l_imm_a1(_f1616(act.get("steer_accel", 0.35)), 0xA4)
                        a.move_l_imm_a1(_f1616(act.get("max_speed", 5.5)), 0xA8)
                    else:
                        a.clr_l_a1(0xA4)
                        a.clr_l_a1(0xA8)
                    a.move_b_imm_a1(mhi & 0xFF, 0xAC)            # $AC=multi_hit_timer
                    a.emit_hex("13 6D 00 5F 00 AD")              # $AD=owner.$5F (spawner anim)
                    a.move_b_imm_a1(0x53 if act.get("kickable") else 0x00, 0xAE)
                # If ROM native FX requested, rebind a1 to genuine 1994 global FX tables + CRAM Line!
                if act["fx_source"] == "rom_native":
                    a.move_l_imm_a1(ROM_NATIVE_FX_META, 0x1C)
                    a.move_l_imm_a1(ROM_NATIVE_FX_BANK, 0x20)
                    a.move_l_imm_a1(ROM_NATIVE_FX_ANIM, 0x50)
                    a.move_l_imm_a1(ROM_NATIVE_FX_HBOX, 0x8C)
                    cram_bits = (int(act["cram_line"]) & 3) << 13
                    a.emit(0x0269, 0x9FFF, 0x0024)  # andi.w #$9FFF, $24(a1)
                    a.emit(0x0069, cram_bits, 0x0024)  # ori.w #cram_bits, $24(a1)
                a.movem_rest(0x07FF)

            elif op == "detonate_stakes":
                fm_code = {"sky_pillar": 0, "impact_burst": 1, "homing_bolt": 2}[act["fx_mode"]]
                sflg = act["set_flag"] if act.get("set_flag") is not None else 0xFF
                shk_f = int(act["shake_frames"]) & 0xFF
                shk_a = int(act["shake_amp"]) & 0x7FFF
                snd_b = 0x8000 if act.get("sound", "explosion") == "explosion" else 0
                a.movem_save(0x3F00)    # save d2-d7
                a.move_w_imm_d(fm_code, 2)
                a.move_w_imm_d(fx_anim & 0xFF, 3)
                a.move_l_imm_d(_f1616(act["launch_vx"]), 4)
                a.move_l_imm_d(_f1616(act["homing_y"]), 5)
                a.move_w_imm_d((shk_f << 8) | (sflg & 0xFF), 6)
                a.move_w_imm_d(snd_b | shk_a, 7)
                a.bsr("forge_detonate_stakes")
                a.movem_rest(0x00FC)    # restore d2-d7

            elif op == "spawn_fx_burst":
                kd = act["kind"]
                if kd == "dash_dust":
                    a.movem_save(0xFFFE); a.jsr_abs(FN_FX_DASH_DUST); a.movem_rest(0x7FFF)
                elif kd == "ground_dust":
                    a.movem_save(0xFFFE); a.jsr_abs(FN_FX_GROUND_DUST); a.movem_rest(0x7FFF)
                elif kd == "black_flame":
                    a.movem_save(0xFFFE); a.jsr_abs(FN_FX_BLACK_FLAME); a.movem_rest(0x7FFF)
                elif kd == "hit_spark":
                    a.movem_save(0xFFFE)
                    a.emit_hex("3A 2D 00 40")       # d5 = caster X
                    dx = int(act["dx"])
                    if dx != 0:
                        a.cmpi_b_a5(0, 0x61)
                        a.beq(f"{auid}_sr")
                        a.emit(0x0445 if dx > 0 else 0x0645, abs(dx))
                        a.bra(f"{auid}_sy")
                        a.label(f"{auid}_sr")
                        a.emit(0x0645 if dx > 0 else 0x0445, abs(dx))
                    a.label(f"{auid}_sy")
                    a.emit_hex("3C 2D 00 44")       # d6 = caster Y
                    dy = int(act["dy"])
                    if dy < 0:
                        a.emit(0x0446, (-dy) & 0xFFFF)
                    elif dy > 0:
                        a.emit(0x0646, dy & 0xFFFF)
                    a.jsr_abs(FN_FX_HIT_SPARK)
                    a.movem_rest(0x7FFF)
                else:
                    # Fixed impact art or this skill's sprite with collisions off.
                    a.movem_save(0xFFE0)
                    slot = int(act["slot"])
                    decorative = kd in ("skill_sprite", "super_impact") and slot_idx == 6
                    if kd in ("bomb_wave", "super_impact") or (decorative and slot == 3):
                        # Slot 3's ordinary 0x70 base has only 16 tiles before
                        # the next fighter page or the stage art (P4).
                        tile_base = 0x0040
                    else:
                        # The small impact uses at most 16 tiles, so each slot
                        # can alternate its own animation without overdraw.
                        tile_base = 0x0040 + (slot - 1) * 24
                    a.move_l_imm_d((tile_base << 16) | (slot * 0x0100), 0)
                    sound_delay = act.get("sound_delay",0)
                    a.move_l_lbl_to_d("sub_obj_delayed_blast" if sound_delay else "sub_obj_once_fx", 1)
                    a.emit_hex("34 2D 00 40 36 2D 00 44")
                    dx, dy = int(act["dx"]), int(act["dy"])
                    if dy < 0:
                        a.emit(0x0443, (-dy) & 0xFFFF)
                    elif dy > 0:
                        a.emit(0x0643, dy & 0xFFFF)
                    if dx != 0:
                        a.cmpi_b_a5(0, 0x61)
                        a.beq(f"{auid}_br")
                        a.emit(0x0442 if dx > 0 else 0x0642, abs(dx))
                        a.bra(f"{auid}_bgo")
                        a.label(f"{auid}_br")
                        a.emit(0x0642 if dx > 0 else 0x0442, abs(dx))
                    a.label(f"{auid}_bgo")
                    a.emit_hex("78 00 7A 00")
                    burst_anim = FX_ANIM_IMPACT_BURST
                    if kd == "bomb_wave":
                        burst_anim = FX_ANIM_BODY_BOMBS_VISUAL
                    elif decorative:
                        burst_anim = FX_ANIM_SUPER_IMPACT_VISUAL if kd == "super_impact" else FX_ANIM_SUPER_VISUAL
                    a.move_w_imm_d(burst_anim, 6)
                    if sound_delay:
                        a.move_w_imm_d(sound_delay,7)
                    else:
                        a.emit_hex("7E 00")
                    a.bsr("spawn_mod_obj")
                    a.movem_rest(0x07FF)
                    if act.get("sound") == "explosion" and not sound_delay:
                        a.movem_save(0x8000)
                        a.emit(0x7000 | BODY_BOMB_BLAST_SFX)
                        a.jsr_abs(FN_QUEUE_BATTLE_SFX)
                        a.movem_rest(0x0001)

            elif op == "camera_shake":
                a.emit(0x0C78, act["frames"], 0xF568)
                a.bgt(f"{auid}_keep")
                a.emit(0x31FC, act["frames"], 0xF568)
                a.emit(0x31FC, act["amplitude"], 0xF56A)
                a.label(f"{auid}_keep")

            elif op == "time_stop_enemies":
                a.emit(0x103C, act["frames"] & 0xFF)  # move.b #frames, d0
                a.bsr("forge_time_stop")

            elif op == "counter_strike":
                if act["clear_hit_flags"]:
                    a.clr_b_a5(0x89)
                if act["refund_hp"] > 0:
                    a.emit_hex("30 2D 00 78")
                    a.emit(0x0640, act["refund_hp"] & 0xFFFF)
                    a.emit(0x0C40, 0x00DF)
                    a.ble(f"{auid}_hp")
                    a.emit(0x303C, 0x00DF)
                    a.label(f"{auid}_hp")
                    a.emit_hex("3B 40 00 78 3B 40 00 7A")
                if act["freeze_enemy"] > 0:
                    a.emit(0x103C, act["freeze_enemy"] & 0xFF)
                    a.bsr("forge_time_stop")

            elif op == "set_velocity":
                vx_raw = _f1616(act["vx"])
                vy_raw = _f1616(act["vy"])
                a.move_l_imm_d(vx_raw, 0)
                a.cmpi_b_a5(0, 0x61)
                a.beq(f"{auid}_vr")
                a.emit_hex("44 80")                 # neg.l d0
                a.label(f"{auid}_vr")
                if act["mode"] == "add":
                    a.emit_hex("D1 AD 00 10")       # add.l d0, $10(a5)
                    if vy_raw != 0:
                        a.move_l_imm_d(vy_raw, 1)
                        a.emit_hex("D3 AD 00 14")
                else:
                    a.emit_hex("2B 40 00 10")       # move.l d0, $10(a5)
                    a.move_l_imm_a5(vy_raw, 0x14)
                if act["apply_now"]:
                    a.emit_hex("20 2D 00 10 D1 AD 00 40")
                    a.emit_hex("30 2D 00 40")
                    a.bsr("clamp_x_d0")
                    a.emit_hex("3B 40 00 40")
                    a.emit_hex("20 2D 00 14 D1 AD 00 44")
                    a.emit_hex("30 2D 00 9C B0 6D 00 44")
                    a.bge(f"{auid}_yok")
                    a.emit_hex("3B 6D 00 9C 00 44")
                    a.clr_w_a5(0x46)
                    a.label(f"{auid}_yok")

            elif op == "steer_velocity":
                if act["allow_x"] and act["speed_x"] > 0:
                    sx = _f1616(act["speed_x"])
                    a.btst_b_a5(3, 0x71)            # Right held?
                    a.beq(f"{auid}_nl")
                    a.move_l_imm_d(sx, 0)
                    a.emit_hex("D1 AD 00 40")
                    a.label(f"{auid}_nl")
                    a.btst_b_a5(2, 0x71)            # Left held?
                    a.beq(f"{auid}_cx")
                    a.move_l_imm_d(sx, 0)
                    a.emit_hex("91 AD 00 40")
                    a.label(f"{auid}_cx")
                    a.emit_hex("30 2D 00 40")
                    a.bsr("clamp_x_d0")
                    a.emit_hex("3B 40 00 40")
                if act["allow_y"] and act["speed_y"] > 0:
                    sy = _f1616(act["speed_y"])
                    a.btst_b_a5(0, 0x71)            # Up held?
                    a.beq(f"{auid}_nd")
                    a.move_l_imm_d(sy, 0)
                    a.emit_hex("91 AD 00 44")
                    a.label(f"{auid}_nd")
                    a.btst_b_a5(1, 0x71)            # Down held?
                    a.beq(f"{auid}_cy")
                    a.move_l_imm_d(sy, 0)
                    a.emit_hex("D1 AD 00 44")
                    a.label(f"{auid}_cy")
                    a.emit_hex("30 2D 00 9C B0 6D 00 44")
                    a.bge(f"{auid}_yok")
                    a.emit_hex("3B 6D 00 9C 00 44")
                    a.clr_w_a5(0x46)
                    a.label(f"{auid}_yok")

            elif op == "teleport":
                dist = int(act["dist"])
                md = act["mode"]
                a.movem_save(0xC020)                # save d0-d1, a2
                if md in ("behind_enemy", "front_of_enemy"):
                    a.bsr("find_enemy")
                    a.emit_hex("20 0A")
                    a.beq(f"{auid}_done")
                    a.emit_hex("30 2A 00 40")       # d0 = enemy X
                    a.emit_hex("B0 6D 00 40")       # cmp.w selfX, enemyX
                    a.blt(f"{auid}_el")             # enemy is to our left
                    # enemy is to our right
                    if md == "behind_enemy":
                        a.emit(0x0640, dist)        # enemyX + dist
                        new_face = 1
                    else:
                        a.emit(0x0440, dist)        # enemyX - dist
                        new_face = 0
                    a.bsr("clamp_x_d0")
                    a.emit_hex("3B 40 00 40")
                    a.clr_w_a5(0x42)
                    if act["auto_face"]:
                        a.move_b_imm_a5(new_face, 0x61)
                        a.emit_hex("00 6D 08 00 00 24" if new_face == 1 else "02 6D F7 FF 00 24")
                    a.bra(f"{auid}_done")
                    a.label(f"{auid}_el")
                    if md == "behind_enemy":
                        a.emit(0x0440, dist)
                        new_face_l = 0
                    else:
                        a.emit(0x0640, dist)
                        new_face_l = 1
                    a.bsr("clamp_x_d0")
                    a.emit_hex("3B 40 00 40")
                    a.clr_w_a5(0x42)
                    if act["auto_face"]:
                        a.move_b_imm_a5(new_face_l, 0x61)
                        a.emit_hex("00 6D 08 00 00 24" if new_face_l == 1 else "02 6D F7 FF 00 24")
                else:
                    # forward / back relative to caster facing
                    a.emit_hex("30 2D 00 40")
                    a.cmpi_b_a5(0, 0x61)
                    a.beq(f"{auid}_fr")
                    a.emit(0x0440 if md == "forward" else 0x0640, dist)
                    a.bra(f"{auid}_fcl")
                    a.label(f"{auid}_fr")
                    a.emit(0x0640 if md == "forward" else 0x0440, dist)
                    a.label(f"{auid}_fcl")
                    a.bsr("clamp_x_d0")
                    a.emit_hex("3B 40 00 40")
                    a.clr_w_a5(0x42)
                a.label(f"{auid}_done")
                a.movem_rest(0x0403)

            elif op == "spawn_clone_decoy":
                a.movem_save(0xFFE0)
                slot_off = int(act["slot"]) * 0x0100
                a.move_l_imm_d((0x0040 << 16) | slot_off, 0)
                a.move_l_lbl_to_d("sub_obj_mod_clone", 1)
                a.emit_hex("34 2D 00 40 36 2D 00 9C")
                dx, dy = int(act["dx"]), int(act["dy"])
                if dy < 0:
                    a.emit(0x0443, (-dy) & 0xFFFF)
                elif dy > 0:
                    a.emit(0x0643, dy & 0xFFFF)
                a.move_l_imm_d(_f1616(act["vx"]), 4)
                a.move_l_imm_d(_f1616(act["vy"]), 5)
                a.cmpi_b_a5(0, 0x61)
                a.beq(f"{auid}_cr")
                a.emit_hex("44 84")
                if dx > 0:
                    a.emit(0x0442, dx)
                elif dx < 0:
                    a.emit(0x0642, -dx)
                a.bra(f"{auid}_cgo")
                a.label(f"{auid}_cr")
                if dx > 0:
                    a.emit(0x0642, dx)
                elif dx < 0:
                    a.emit(0x0442, -dx)
                a.label(f"{auid}_cgo")
                a.emit_hex("7C 00 1C 2D 00 61 E1 4E")
                a.emit(0x0046, FX_ANIM_CLONE_CAST & 0xFF)
                a.move_w_imm_d(int(act["delay"]), 7)
                a.bsr("spawn_mod_obj")
                if act["action"] == "vanish":
                    a.move_w_imm_a1(1, 0x4A)
                else:
                    a.move_w_imm_a1(fx_anim & 0xFF, 0x4A)
                    a.move_l_imm_d(_f1616(act["fire_vx"]), 0)
                    a.cmpi_b_a5(0, 0x61)
                    a.beq(f"{auid}_fvx")
                    a.emit_hex("44 80")
                    a.label(f"{auid}_fvx")
                    a.emit_hex("23 40 00 4C")
                    a.move_l_imm_a1(_f1616(act["fire_vy"]), 0x54)
                a.movem_rest(0x07FF)

            elif op == "modify_vitals":
                dhp = int(act["self_hp"])
                if dhp != 0:
                    a.emit_hex("30 2D 00 78")
                    if dhp > 0:
                        a.emit(0x0640, dhp)
                        a.emit(0x0C40, 0x00DF)
                        a.ble(f"{auid}_hp")
                        a.emit(0x303C, 0x00DF)
                    else:
                        a.emit(0x0440, -dhp)
                        a.bgt(f"{auid}_hp")
                        a.emit(0x303C, 0x0001)
                    a.label(f"{auid}_hp")
                    a.emit_hex("3B 40 00 78 3B 40 00 7A")
                dsp = int(act["self_sp"])
                if dsp != 0:
                    a.emit_hex("30 2D 00 B8")
                    if dsp > 0:
                        a.emit(0x0640, dsp)
                        a.emit(0x0C40, 0x00DF)
                        a.ble(f"{auid}_sp")
                        a.emit(0x303C, 0x00DF)
                    else:
                        a.emit(0x0440, -dsp)
                        a.bge(f"{auid}_sp")
                        a.emit_hex("70 00")
                    a.label(f"{auid}_sp")
                    a.emit_hex("3B 40 00 B8")
                esp = int(act["enemy_sp"])
                if esp != 0:
                    a.movem_save(0xC020)
                    a.bsr("find_enemy")
                    a.emit_hex("20 0A")
                    a.beq(f"{auid}_esp_d")
                    a.emit_hex("30 2A 00 B8")
                    if esp > 0:
                        a.emit(0x0640, esp)
                        a.emit(0x0C40, 0x00DF)
                        a.ble(f"{auid}_esp_w")
                        a.emit(0x303C, 0x00DF)
                    else:
                        a.emit(0x0440, -esp)
                        a.bge(f"{auid}_esp_w")
                        a.emit_hex("70 00")
                    a.label(f"{auid}_esp_w")
                    a.emit_hex("35 40 00 B8")       # move.w d0, $B8(a2)
                    a.label(f"{auid}_esp_d")
                    a.movem_rest(0x0403)

            elif op == "buff_aura":
                if act["set_armor"]:
                    a.emit(0x08ED, 0x0004, 0x0064)  # bset.b #4, $64(a5)
                if act["atk_mult"] >= 2:
                    a.emit_hex("10 2D 00 65 E3 08 1B 40 00 65")  # $65 <<= 1
                if act["black_flame"]:
                    a.movem_save(0xFFFE); a.jsr_abs(FN_FX_BLACK_FLAME); a.movem_rest(0x7FFF)
            elif op == "equip_body_bombs":
                charges = int(act.get("charges",1)) if "body_bombs_draw" in a.labels else 0
                damage = act["bonus_damage"]
                if charges == 2 and act.get("launch_on_hit"):
                    damage |= 1 << BODY_BOMB_LAUNCH_BIT
                a.move_w_imm_a5((charges << 8) | damage, BODY_BOMBS_BONUS)

            elif op == "lane_shift":
                dlt = int(act["delta"])
                if dlt < 0:
                    a.emit(0x042D, (-dlt) & 0xFF, 0x0026)  # subi.b #n, $26(a5)
                elif dlt > 0:
                    a.emit(0x062D, dlt & 0xFF, 0x0026)     # addi.b #n, $26(a5)

            elif op == "switch_lane":
                if not is_air:
                    a.clr_b_a5(0x4C)
                    a.jmp_abs(0x0186C4)  # Native lane transition, including ground height and draw depth.

            elif op == "play_voice":
                _emit_play_voice_local(a, act["voice_slot"], voice_codes)

            elif op == "jump_kf":
                a.move_b_imm_a5(act["kf"] & 0xFF, 0x59)
                a.clr_b_a5(0x5B)

            elif op == "set_anim":
                a.move_b_imm_a5(act["anim_id"] & 0xFF, 0x5F)
                a.clr_b_a5(0x59)
                a.clr_b_a5(0x5B)
                a.clr_b_a5(0x60)

            elif op == "set_flag":
                if act["value"] == 1:
                    a.emit(0x08ED, act["flag"] & 0xFF, 0x004D)  # bset.b #flg, $4D(a5)
                else:
                    a.emit(0x08AD, act["flag"] & 0xFF, 0x004D)  # bclr.b #flg, $4D(a5)

            elif op == "end_move":
                a.clr_b_a5(0x4C)
                a.emit_hex("3B 6D 00 9C 00 44")
                a.clr_w_a5(0x46)
                a.jsr_abs(FN_TO_NEUTRAL)
                a.jmp_abs(FN_FIGHTER_EXIT)

            elif op == "overcharge_spirit_gun":
                sp_drain = int(act.get("sp_drain_per_frame", 2))
                cram_bits = (int(act.get("cram_line", 2)) & 3) << 13
                flgs = (
                    (0x01 if act.get("triple_normal_shots", True) else 0)
                    | (0x10 if act.get("guard_grind", True) else 0)
                    | (0x20 if act.get("toguro_beam_clash", True) else 0)
                )
                max_ticks = int(act.get("max_grind_ticks", 46))
                a.movem_save(0x3C00)    # save d2-d5
                a.move_w_imm_d(sp_drain, 2)
                a.move_w_imm_d(cram_bits, 3)
                a.move_w_imm_d(flgs, 4)
                a.move_w_imm_d(max_ticks, 5)
                a.bsr("forge_overcharge_tick")
                a.movem_rest(0x003C)    # restore d2-d5

            elif op == "nine_dragons_barrage":
                dcnt = int(act.get("dragon_count", 9)) & 0xFF
                stag = int(act.get("stagger_frames", 4)) & 0xFF
                dmg = int(act.get("damage_per_dragon", 14)) & 0xFF
                chip = int(act.get("chip_per_dragon", 3)) & 0xFF
                c_p2 = 1 if act.get("consume_phase2", True) else 0
                cline = int(act.get("cram_line", 2)) & 3
                a.movem_save(0x3800)    # save d2-d4
                a.move_w_imm_d((stag << 8) | dcnt, 2)
                a.move_w_imm_d((chip << 8) | dmg, 3)
                a.move_w_imm_d((c_p2 << 8) | cline, 4)
                a.bsr("forge_nine_dragons_tick")
                a.movem_rest(0x001C)    # restore d2-d4

    # End of all rules -> advance elapsed tick counter $4F(a5) and exit state frame cleanly!
    a.label(f"{uid}_r{len(script['rules'])}")
    a.emit(0x522D, 0x004F)              # addq.b #1, $4F(a5)
    a.bra(exit_lbl)
