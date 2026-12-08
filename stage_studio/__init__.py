# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
"""YYH Stage Studio (幽游白书 · 魔强统一战 地图工坊) — Modular Custom Arena & Gimmick Mod IDE."""
from __future__ import annotations

from pathlib import Path
from typing import Any

__version__ = "1.0.0"

STUDIO_DIR = Path(__file__).resolve().parent
REPO_DIR = STUDIO_DIR.parent
PROJECTS_DIR = STUDIO_DIR / "projects"
STAGE_MODS_DIR = REPO_DIR / "stage_mods"
HD_PACKS_DIR = REPO_DIR / "hd_packs"
DEFAULT_PORT = 19970

# 8 Official Mega Drive Stage Templates (for ROM VDP camera/scroll & default 1994 BGM selection)
VANILLA_STAGES: tuple[dict[str, Any], ...] = (
    {"id": 0,  "slug": "00_dark_tournament",  "name_zh": "暗黑武术会场", "name_en": "Dark Tournament",  "bgm_zh": "暗黑武术会热血主旋律", "scroll_note": "标准双层视差 + 稳定地面"},
    {"id": 2,  "slug": "02_maze_castle",      "name_zh": "迷宫城",       "name_en": "Maze Castle",      "bgm_zh": "四圣兽迷宫城紧张曲",   "scroll_note": "云层/瀑布多段分层卷轴"},
    {"id": 4,  "slug": "04_subspace",         "name_zh": "亚空间",       "name_en": "Subspace",         "bgm_zh": "异次元空间迷幻电子乐", "scroll_note": "高速透视感卷轴"},
    {"id": 6,  "slug": "06_makai_plateau",    "name_zh": "魔界荒原",     "name_en": "Makai Plateau",    "bgm_zh": "魔界荒原肃杀决战曲",   "scroll_note": "大场景平滑远景视差（推荐通用底板）"},
    {"id": 8,  "slug": "08_sensui_cave",      "name_zh": "仙水洞穴",     "name_en": "Sensui's Cave",    "bgm_zh": "仙水洞窟压迫感主题曲", "scroll_note": "洞窟暗景平缓卷轴"},
    {"id": 10, "slug": "10_dark_forest",      "name_zh": "幽暗森林",     "name_en": "Dark Forest",      "bgm_zh": "暗黑森林诡谲战斗曲",   "scroll_note": "巨木竖向延伸大景深"},
    {"id": 12, "slug": "12_dimensional_ruins","name_zh": "次元废墟",     "name_en": "Dimensional Ruins","bgm_zh": "次元废墟苍凉激战曲",   "scroll_note": "遗迹双层远景视差"},
    {"id": 14, "slug": "14_moonlit_wilderness","name_zh": "月夜荒野",    "name_en": "Moonlit Wilderness","bgm_zh": "月夜宿命对决主题曲",  "scroll_note": "宽阔月夜平滑视差（推荐通用底板）"},
)
VANILLA_STAGE_MAP: dict[int, dict[str, Any]] = {s["id"]: s for s in VANILLA_STAGES}

WEATHER_TYPES: tuple[dict[str, Any], ...] = (
    {"id": "none",        "name_zh": "无天气特效",   "name_en": "None",             "default_color": "#ffffff"},
    {"id": "embers",      "name_zh": "熔岩余烬",     "name_en": "Volcanic Embers",  "default_color": "#ff7a29"},
    {"id": "rain",        "name_zh": "倾盆暴雨",     "name_en": "Heavy Rain",       "default_color": "#93c5fd"},
    {"id": "snow",        "name_zh": "极寒飘雪",     "name_en": "Snowfall",         "default_color": "#e0f2fe"},
    {"id": "petals",      "name_zh": "樱花/灵瓣飘落","name_en": "Drifting Petals",  "default_color": "#fda4af"},
    {"id": "spirit_orbs", "name_zh": "灵力光尘上升", "name_en": "Spirit Orbs",      "default_color": "#38bdf8"},
    {"id": "lightning",   "name_zh": "雷暴闪电",     "name_en": "Thunderstorm",     "default_color": "#bfdbfe"},
    {"id": "sandstorm",   "name_zh": "魔界风沙",     "name_en": "Sandstorm",        "default_color": "#fcd34d"},
    {"id": "matrix_rain", "name_zh": "赛博数据雨",   "name_en": "Cyber Data Rain",  "default_color": "#22d3ee"},
)
VALID_WEATHER_IDS = {w["id"] for w in WEATHER_TYPES}

GIMMICK_TYPES: tuple[dict[str, Any], ...] = (
    {"id": "spirit_well",      "icon": "💠", "name_zh": "灵力涌泉",   "name_en": "Spirit Well",      "unit": "SP/s",  "default_power": 28.0, "default_color": "#38bdf8", "desc_zh": "站在区域内快速恢复灵力，抢占中场放超杀"},
    {"id": "heal_zone",        "icon": "💚", "name_zh": "灵泉疗愈区", "name_en": "Healing Sanctuary","unit": "HP/s",  "default_power": 10.0, "default_color": "#22c55e", "desc_zh": "站在区域内缓慢回复生命值"},
    {"id": "hazard_burn",      "icon": "🔥", "name_zh": "岩浆灼烧带", "name_en": "Magma Hazard",     "unit": "DPS",   "default_power": 14.0, "default_color": "#f97316", "desc_zh": "喷发或持续灼烧区域内角色，制造走位压迫"},
    {"id": "jump_pad",         "icon": "🚀", "name_zh": "弹射升空板", "name_en": "Launch Pad",       "unit": "VY",    "default_power": 7.5,  "default_color": "#facc15", "desc_zh": "踩上瞬间将角色弹射至高空，开启立体空战连段"},
    {"id": "lightning_strike", "icon": "⚡", "name_zh": "天雷落雷区", "name_en": "Sky Lightning",    "unit": "DMG",   "default_power": 16.0, "default_color": "#93c5fd", "desc_zh": "周期性预警后降下天雷轰击并浮空击飞"},
    {"id": "speed_wind",       "icon": "🌪️", "name_zh": "疾风推送带", "name_en": "Gale Zone",        "unit": "PX/f",  "default_power": 2.2,  "default_color": "#2dd4bf", "desc_zh": "区域内产生强烈水平风力（正数向右，负数向左）"},
    {"id": "ice_slide",        "icon": "❄️", "name_zh": "寒冰滑行带", "name_en": "Ice Floor",        "unit": "SLIDE", "default_power": 10.0, "default_color": "#7dd3fc", "desc_zh": "地面结冰打滑，冲刺与移动自带惯性滑行"},
    {"id": "power_altar",      "icon": "🔮", "name_zh": "狂暴增幅坛", "name_en": "Fury Altar",       "unit": "SP/s",  "default_power": 16.0, "default_color": "#e879f9", "desc_zh": "占据祭坛获得攻击倍率强化与灵力增幅"},
)
GIMMICK_TYPE_MAP: dict[str, dict[str, Any]] = {g["id"]: g for g in GIMMICK_TYPES}

STAGE_THEMES: tuple[dict[str, Any], ...] = (
    {
        "id": "volcanic_caldera",
        "name_zh": "焦热魔界 · 熔岩火山口",
        "name_en": "Volcanic Caldera",
        "desc_zh": "熔岩桥与喷发火口，配备周期熔岩灼烧带、灵力涌泉与上升余烬粒子",
        "base_stage_id": 6,
        "visual": {
            "scroll_a_mul": 1.0, "scroll_b_mul": 0.55, "auto_scroll_b_x": 6.0,
            "ambient_tint": [1.04, 0.96, 0.92], "brightness": 1.02, "contrast": 1.06, "saturation": 1.08,
            "fog_color": [0.35, 0.08, 0.03], "fog_strength": 0.22, "vignette": 0.20,
            "weather_type": "embers", "weather_intensity": 0.85, "weather_speed": 1.15, "weather_color": [1.0, 0.48, 0.14],
            "show_zone_overlays": False, "show_stage_banner": False,
        },
        "rules": {
            "lane_mode": "dual", "gravity_scale": 0.95, "wind_force": 0.0,
            "spirit_regen": 4.0, "hp_regen": 0.0, "hp_regen_lethal": False,
            "start_sp_pct": 35, "red_hp_mode": False, "arena_left_pct": 0.0, "arena_right_pct": 1.0,
        },
        "gimmicks": [
            {"enabled": True, "type": "spirit_well", "name": "中央灵脉涌泉", "x_min": 0.43, "x_max": 0.57, "lane": "both", "interval_frames": 0, "active_frames": 120, "power": 28.0, "color": "#38bdf8"},
            {"enabled": True, "type": "hazard_burn", "name": "左侧岩浆裂口", "x_min": 0.10, "x_max": 0.24, "lane": "front", "interval_frames": 240, "active_frames": 90, "power": 15.0, "color": "#ff551a"},
            {"enabled": True, "type": "hazard_burn", "name": "右侧岩浆裂口", "x_min": 0.76, "x_max": 0.90, "lane": "front", "interval_frames": 240, "active_frames": 90, "power": 15.0, "color": "#ff551a"},
            {"enabled": True, "type": "jump_pad",    "name": "后线热气流弹射", "x_min": 0.44, "x_max": 0.56, "lane": "back",  "interval_frames": 0, "active_frames": 120, "power": 7.6,  "color": "#facc15"},
        ],
    },
    {
        "id": "cyber_rooftop",
        "name_zh": "赛博霓虹 · 摩天楼天台",
        "name_en": "Cyberpunk Neon Rooftop",
        "desc_zh": "2099 雨夜霓虹摩天楼顶，数据雨特效 + 满灵力开局 + 高速能量弹射平台",
        "base_stage_id": 4,
        "visual": {
            "scroll_a_mul": 1.0, "scroll_b_mul": 0.45, "auto_scroll_b_x": 4.0,
            "ambient_tint": [0.95, 1.00, 1.08], "brightness": 1.00, "contrast": 1.08, "saturation": 1.12,
            "fog_color": [0.06, 0.04, 0.20], "fog_strength": 0.18, "vignette": 0.22,
            "weather_type": "matrix_rain", "weather_intensity": 0.70, "weather_speed": 1.10, "weather_color": [0.16, 0.92, 1.0],
            "show_zone_overlays": False, "show_stage_banner": False,
        },
        "rules": {
            "lane_mode": "dual", "gravity_scale": 0.90, "wind_force": 0.0,
            "spirit_regen": 8.0, "hp_regen": 0.0, "hp_regen_lethal": False,
            "start_sp_pct": 100, "red_hp_mode": False, "arena_left_pct": 0.0, "arena_right_pct": 1.0,
        },
        "gimmicks": [
            {"enabled": True, "type": "jump_pad",    "name": "左侧磁浮跳板", "x_min": 0.18, "x_max": 0.30, "lane": "both", "interval_frames": 0, "active_frames": 120, "power": 8.0, "color": "#facc15"},
            {"enabled": True, "type": "jump_pad",    "name": "右侧磁浮跳板", "x_min": 0.70, "x_max": 0.82, "lane": "both", "interval_frames": 0, "active_frames": 120, "power": 8.0, "color": "#facc15"},
            {"enabled": True, "type": "power_altar", "name": "中枢超频节点", "x_min": 0.44, "x_max": 0.56, "lane": "front","interval_frames": 0, "active_frames": 120, "power": 22.0,"color": "#e879f9"},
        ],
    },
    {
        "id": "moonlit_shrine",
        "name_zh": "月下竹林 · 灵界神社",
        "name_en": "Moonlit Bamboo Shrine",
        "desc_zh": "满月朱红鸟居与飘落樱瓣，纯正竞技平衡场配中场灵泉微疗",
        "base_stage_id": 14,
        "visual": {
            "scroll_a_mul": 1.0, "scroll_b_mul": 0.50, "auto_scroll_b_x": 2.5,
            "ambient_tint": [0.98, 0.97, 1.05], "brightness": 1.02, "contrast": 1.04, "saturation": 1.05,
            "fog_color": [0.08, 0.10, 0.22], "fog_strength": 0.16, "vignette": 0.16,
            "weather_type": "petals", "weather_intensity": 0.80, "weather_speed": 0.90, "weather_color": [1.0, 0.68, 0.78],
            "show_zone_overlays": False, "show_stage_banner": False,
        },
        "rules": {
            "lane_mode": "dual", "gravity_scale": 1.0, "wind_force": 0.0,
            "spirit_regen": 2.0, "hp_regen": 0.0, "hp_regen_lethal": False,
            "start_sp_pct": 25, "red_hp_mode": False, "arena_left_pct": 0.0, "arena_right_pct": 1.0,
        },
        "gimmicks": [
            {"enabled": True, "type": "heal_zone",   "name": "鸟居灵泉", "x_min": 0.44, "x_max": 0.56, "lane": "back", "interval_frames": 0, "active_frames": 120, "power": 8.0, "color": "#34d399"},
            {"enabled": True, "type": "spirit_well", "name": "石灯灵韵", "x_min": 0.44, "x_max": 0.56, "lane": "front","interval_frames": 0, "active_frames": 120, "power": 18.0,"color": "#38bdf8"},
        ],
    },
    {
        "id": "glacial_citadel",
        "name_zh": "极寒冰渊 · 极光冰晶殿",
        "name_en": "Glacial Aurora Citadel",
        "desc_zh": "极光漫天的冰川圣殿，大雪纷飞 + 寒冰滑行地面 + 冰封疾风",
        "base_stage_id": 8,
        "visual": {
            "scroll_a_mul": 1.0, "scroll_b_mul": 0.50, "auto_scroll_b_x": 3.5,
            "ambient_tint": [0.92, 1.02, 1.10], "brightness": 1.04, "contrast": 1.05, "saturation": 1.06,
            "fog_color": [0.10, 0.24, 0.38], "fog_strength": 0.20, "vignette": 0.15,
            "weather_type": "snow", "weather_intensity": 0.90, "weather_speed": 1.05, "weather_color": [0.88, 0.96, 1.0],
            "show_zone_overlays": False, "show_stage_banner": False,
        },
        "rules": {
            "lane_mode": "dual", "gravity_scale": 1.0, "wind_force": -0.6,
            "spirit_regen": 3.0, "hp_regen": 0.0, "hp_regen_lethal": False,
            "start_sp_pct": 0, "red_hp_mode": False, "arena_left_pct": 0.0, "arena_right_pct": 1.0,
        },
        "gimmicks": [
            {"enabled": True, "type": "ice_slide",   "name": "中央冰面滑道", "x_min": 0.28, "x_max": 0.72, "lane": "both", "interval_frames": 0, "active_frames": 120, "power": 12.0, "color": "#7dd3fc"},
            {"enabled": True, "type": "spirit_well", "name": "冰晶魔力核",   "x_min": 0.45, "x_max": 0.55, "lane": "front","interval_frames": 0, "active_frames": 120, "power": 24.0, "color": "#38bdf8"},
        ],
    },
    {
        "id": "spirit_temple",
        "name_zh": "灵界浮空 · 天空神殿",
        "name_en": "Celestial Spirit Temple",
        "desc_zh": "云端之上的低重力灵界圣域，浮空连招爽感拉满 + 灵光上升粒子",
        "base_stage_id": 0,
        "visual": {
            "scroll_a_mul": 1.0, "scroll_b_mul": 0.45, "auto_scroll_b_x": 7.5,
            "ambient_tint": [1.04, 1.02, 0.96], "brightness": 1.05, "contrast": 1.03, "saturation": 1.06,
            "fog_color": [0.22, 0.30, 0.46], "fog_strength": 0.14, "vignette": 0.10,
            "weather_type": "spirit_orbs", "weather_intensity": 0.85, "weather_speed": 0.95, "weather_color": [0.45, 0.90, 1.0],
            "show_zone_overlays": False, "show_stage_banner": False,
        },
        "rules": {
            "lane_mode": "dual", "gravity_scale": 0.70, "wind_force": 0.0,
            "spirit_regen": 10.0, "hp_regen": 1.5, "hp_regen_lethal": False,
            "start_sp_pct": 50, "red_hp_mode": False, "arena_left_pct": 0.0, "arena_right_pct": 1.0,
        },
        "gimmicks": [
            {"enabled": True, "type": "jump_pad",    "name": "圣域跃迁阵", "x_min": 0.43, "x_max": 0.57, "lane": "both", "interval_frames": 0, "active_frames": 120, "power": 8.4, "color": "#facc15"},
            {"enabled": True, "type": "spirit_well", "name": "左翼灵泉",   "x_min": 0.14, "x_max": 0.26, "lane": "both", "interval_frames": 0, "active_frames": 120, "power": 25.0,"color": "#38bdf8"},
            {"enabled": True, "type": "spirit_well", "name": "右翼灵泉",   "x_min": 0.74, "x_max": 0.86, "lane": "both", "interval_frames": 0, "active_frames": 120, "power": 25.0,"color": "#38bdf8"},
        ],
    },
    {
        "id": "storm_coliseum",
        "name_zh": "雷暴古斗技场 · 铁笼决斗",
        "name_en": "Thunderstorm Cage Coliseum",
        "desc_zh": "暴雨雷电笼罩的狭窄古斗技场，周期天雷轰击 + 紧凑铁笼边界 + 红血激斗",
        "base_stage_id": 12,
        "visual": {
            "scroll_a_mul": 1.0, "scroll_b_mul": 0.55, "auto_scroll_b_x": 9.0,
            "ambient_tint": [0.90, 0.96, 1.08], "brightness": 0.96, "contrast": 1.12, "saturation": 0.96,
            "fog_color": [0.08, 0.12, 0.24], "fog_strength": 0.24, "vignette": 0.26,
            "weather_type": "lightning", "weather_intensity": 0.95, "weather_speed": 1.25, "weather_color": [0.78, 0.90, 1.0],
            "show_zone_overlays": False, "show_stage_banner": False,
        },
        "rules": {
            "lane_mode": "single_front", "gravity_scale": 1.05, "wind_force": 0.0,
            "spirit_regen": 12.0, "hp_regen": 0.0, "hp_regen_lethal": False,
            "start_sp_pct": 100, "red_hp_mode": False, "arena_left_pct": 0.14, "arena_right_pct": 0.86,
        },
        "gimmicks": [
            {"enabled": True, "type": "lightning_strike", "name": "中场天雷轰击", "x_min": 0.42, "x_max": 0.58, "lane": "both", "interval_frames": 240, "active_frames": 30, "power": 18.0, "color": "#93c5fd"},
            {"enabled": True, "type": "power_altar",      "name": "雷霆战魂坛",   "x_min": 0.26, "x_max": 0.36, "lane": "front","interval_frames": 0,   "active_frames": 120,"power": 20.0, "color": "#e879f9"},
            {"enabled": True, "type": "power_altar",      "name": "雷霆战魂坛·右","x_min": 0.64, "x_max": 0.74, "lane": "front","interval_frames": 0,   "active_frames": 120,"power": 20.0, "color": "#e879f9"},
        ],
    },
)
STAGE_THEME_MAP: dict[str, dict[str, Any]] = {t["id"]: t for t in STAGE_THEMES}


def default_stage_config(
    stage_id: str,
    name_zh: str = "",
    name_en: str = "",
    author: str = "Community",
    theme_id: str | None = None,
) -> dict[str, Any]:
    theme = STAGE_THEME_MAP.get(theme_id or "")
    base_stage_id = int(theme["base_stage_id"]) if theme else 6
    vis = dict(theme["visual"]) if theme else {
        "scroll_a_mul": 1.0, "scroll_b_mul": 0.55, "scroll_overlay_mul": -1.0, "overlay_lock_y": True, "auto_scroll_b_x": 0.0,
        "ambient_tint": [1.0, 1.0, 1.0], "brightness": 1.0, "contrast": 1.0, "saturation": 1.0,
        "fog_color": [0.08, 0.10, 0.18], "fog_strength": 0.0, "vignette": 0.12,
        "weather_type": "none", "weather_intensity": 0.65, "weather_speed": 1.0, "weather_color": [0.85, 0.92, 1.0],
        "show_zone_overlays": False, "show_stage_banner": False,
    }
    vis.setdefault("scroll_overlay_mul", -1.0)
    vis.setdefault("overlay_lock_y", True)
    rules = dict(theme["rules"]) if theme else {
        "lane_mode": "dual", "gravity_scale": 1.0, "wind_force": 0.0,
        "spirit_regen": 0.0, "hp_regen": 0.0, "hp_regen_lethal": False,
        "start_sp_pct": 0, "red_hp_mode": False, "arena_left_pct": 0.0, "arena_right_pct": 1.0,
    }
    gimmicks = [dict(g) for g in theme["gimmicks"]] if theme else []
    return {
        "schema_version": "1.0",
        "id": stage_id,
        "name": name_zh or (theme["name_zh"] if theme else stage_id),
        "name_en": name_en or (theme["name_en"] if theme else stage_id),
        "version": "1.0",
        "author": author,
        "description": theme["desc_zh"] if theme else "自定义双层高清战斗地图与地形机关模组",
        "description_en": (theme["name_en"] if theme else stage_id) + " custom HD-2D battle arena mod",
        "theme": theme_id or "custom",
        "base_stage_id": base_stage_id,
        "visual": vis,
        "audio": {
            "bgm_mode": "vanilla",
            "bgm_volume": 0.72,
            "core_audio_mix": 0.45,
            "bgm_filename": "",
        },
        "rules": rules,
        "gimmicks": gimmicks,
    }
