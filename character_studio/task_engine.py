"""Unified Co-Creation Task & Prompt Engine (`yyh-studio-task/1`).

Single source of truth for Character Studio, HD Pack Studio, Stage Studio,
and the Electron Launcher.

Design laws (from 2026-12-17 Co-Creation Upgrade Plan):
  1. Priority order: Explicit player goal > active selection & preserve list >
     real project facts > optional suggestions.
  2. Never silently inject unrequested presets (e.g., `steerable_dragon_absorb`),
     never force "7 slots / 5-hit super / gimmicks / custom BGM / 8 voice tracks"
     when the player did not ask for them.
  3. Cleanly adapt to 3 collaboration modes:
     - `local`: full local Agent with HTTP/SDK access + real project_id & base_revision
     - `local_no_image`: local Agent without image generation -> emits structured
       art relay sheet pack ONLY when art is needed, with strictly separated rules
       for `original` (pixel 112x112) vs `hd_skin` (L4 HD 4x4 ref-grid).
     - `web_chat`: pure web chat AI -> strictly self-contained Studio UI steps,
       verification checklist, and minimal handback info; NEVER leaks `127.0.0.1`,
       `localhost`, SDK code, `export_and_install`, or local file paths.
  4. Support multi-round continuation (`continue` / `section`) carrying real
     `project_id`, `base_revision`, `selection`, `preserve`, and previous-round
     player feedback ("what was approved -> what felt wrong -> allowed scope ->
     how to prove improvement").
"""
from __future__ import annotations

from typing import Any

SCHEMA_VERSION = "yyh-studio-task/1"

VALID_STUDIOS = ("character", "hd", "stage")
VALID_ROUTES = (
    "vanilla_tuning",
    "vanilla_skill_mod",
    "original",
    "hd_skin",
    "stage",
    "continue",
    "section",
    "skill_forge",
)

MECHANIC_LABELS: dict[str, dict[str, str]] = {
    "steerable_dragon_absorb": {
        "zh": "遥控召唤与自吸收强化 (`steerable_dragon_absorb`)",
        "en": "Steerable summon + self-absorb buff (`steerable_dragon_absorb`)",
    },
    "kickable_stake_detonate": {
        "zh": "可踢设置物与连锁引爆 (`kickable_stake_setup` + `stake_chain_detonate`)",
        "en": "Kickable setup stakes + chain detonation (`kickable_stake_setup` + `stake_chain_detonate`)",
    },
    "true_parry_counter": {
        "zh": "原生弹刀当身与反波 (`true_parry_counter`)",
        "en": "Native melee parry + projectile reflect (`true_parry_counter`)",
    },
    "orbit_body_bombs": {
        "zh": "绕身双弹与近战爆破 (`orbit_body_bombs`)",
        "en": "Orbiting body bombs + melee blast (`orbit_body_bombs`)",
    },
    "decoy_lane_switch": {
        "zh": "残影射弹与原生换线 (`decoy_lane_switch`)",
        "en": "Delayed-fire decoy + native lane switch (`decoy_lane_switch`)",
    },
    "overcharge_beam": {
        "zh": "轻按连射 / 长按蓄力对波 (`overcharge_reigun_triple`)",
        "en": "Tap multi-shot / hold guard-grinding beam (`overcharge_reigun_triple`)",
    },
    "time_stop_setup": {
        "zh": "时停布局 (`time_stop_enemies` + `end_move`)",
        "en": "Enemy time-stop setup (`time_stop_enemies` + `end_move`)",
    },
}

PHYSIQUE_LABELS: dict[str, dict[str, str]] = {
    "yusuke": {"zh": "灵巧标准 (~63px 站高 · 走路 24-30f)", "en": "Agile (~63px idle · 24-30f walk)"},
    "kuwabara": {"zh": "均衡武斗 (~71px 站高 · 走路 28-36f)", "en": "Balanced (~71px idle · 28-36f walk)"},
    "sensui": {"zh": "修长优雅 (~80px 站高 · 走路 36-52f)", "en": "Tall & poised (~80px idle · 36-52f walk)"},
    "toguro": {"zh": "魁梧力量 (~84px 站高 · 走路 34-44f)", "en": "Heavy powerhouse (~84px idle · 34-44f walk)"},
}

CHAR_TAB_LABELS: dict[str, dict[str, str]] = {
    "anim": {"zh": "动画与判定", "en": "Animations & Hitboxes"},
    "sprites": {"zh": "精灵与瓦片", "en": "Sprites & Tiles"},
    "palettes": {"zh": "4P 调色板", "en": "4P Palettes"},
    "skills": {"zh": "技能与特效", "en": "Skills & FX"},
    "voices": {"zh": "声音配音", "en": "Voices"},
    "profile": {"zh": "档案与 HUD", "en": "Profile & HUD"},
    "build": {"zh": "导出与试玩", "en": "Export & Playtest"},
}

STAGE_TAB_LABELS: dict[str, dict[str, str]] = {
    "layers": {"zh": "舞台画布", "en": "Stage Canvas"},
    "visual": {"zh": "光影天气", "en": "Lighting & Weather"},
    "gimmicks": {"zh": "地形机关", "en": "Terrain Gimmicks"},
    "audio": {"zh": "音乐底板", "en": "Audio & Base Stage"},
    "publish": {"zh": "质检发布", "en": "Audit & Publish"},
}

HD_TAB_LABELS: dict[str, dict[str, str]] = {
    "fighters": {"zh": "角色帧绘制", "en": "Fighter Frames"},
    "portraits": {"zh": "头像立绘", "en": "Portraits"},
    "stages": {"zh": "高清舞台", "en": "HD Stages"},
    "publish": {"zh": "质检与导出", "en": "Audit & Export"},
}


def normalize_agent_mode(raw: str | None) -> str:
    val = str(raw or "local").strip().lower()
    if val in ("web_chat", "web", "chat"):
        return "web_chat"
    if val in ("local_no_image", "no_imagegen", "no_image", "relay"):
        return "local_no_image"
    return "local"


def normalize_route(raw: str | None, *, studio: str = "character", project_kind: str = "") -> str:
    val = str(raw or "").strip().lower()
    if val in ("vanilla_tuning", "tune", "tuning", "tune_move"):
        return "vanilla_tuning"
    if val in ("vanilla", "vanilla_skill_mod", "vanilla_mod"):
        return "vanilla_skill_mod"
    if val in ("original", "new_original"):
        return "original"
    if val in ("hd_skin", "hd", "skin", "reskin"):
        return "hd_skin"
    if val in ("stage", "new_stage", "remix_stage"):
        return "stage"
    if val in ("continue", "refine", "iterate"):
        return "continue"
    if val in ("section",):
        return "section"
    if val in ("skill_forge", "skill"):
        return "skill_forge"
    if studio == "hd":
        return "hd_skin"
    if studio == "stage":
        return "stage"
    if project_kind == "vanilla_mod":
        return "vanilla_tuning"
    return "original"


def _normalize_list(raw: Any) -> list[str]:
    if not raw:
        return []
    if isinstance(raw, str):
        parts = [p.strip() for p in raw.replace("；", ";").replace("\n", ";").split(";")]
        return [p for p in parts if p]
    if isinstance(raw, (list, tuple)):
        return [str(x).strip() for x in raw if str(x).strip()]
    return []


def _needs_art_relay(route: str, goal: str, selection: dict[str, Any], art_needed: Any) -> bool:
    if isinstance(art_needed, bool):
        return art_needed
    if route in ("original", "hd_skin"):
        return True
    if route == "stage":
        if _stage_wants_weather_only(goal, {}):
            return False
        tab = str(selection.get("tab") or "").lower()
        return tab in ("", "layers")
    if route in ("vanilla_tuning", "vanilla_skill_mod", "skill_forge"):
        # Vanilla tuning & skill mods need 0 sprite drawing unless user explicitly asks for custom FX art
        g = goal.lower()
        return any(k in g for k in ("画", "贴图", "皮肤", "换皮", "特效图", "sprite", "artwork", "draw"))
    if route in ("continue", "section"):
        tab = str(selection.get("tab") or "").lower()
        if tab in ("sprites", "fighters", "portraits", "layers"):
            return True
        g = goal.lower()
        return any(k in g for k in ("画", "重绘", "换皮", "皮肤", "立绘", "背景", "sprite", "redraw", "portrait"))
    return False


def _stage_wants_gimmicks(goal: str, project: dict[str, Any]) -> bool:
    g = goal.lower()
    if any(k in g for k in (
        "不要机关", "无机关", "纯视觉", "不要地形机关", "不要改变对战规则", "不改对战规则", "不改规则",
        "no gimmick", "visual only", "visual-only", "without gimmick", "don't change rules", "keep rules",
    )):
        return False
    if any(k in g for k in ("机关", "岩浆", "跳板", "灵泉", "天雷", "冰面", "gimmick", "hazard", "lava", "jump pad")):
        return True
    return int(project.get("gimmick_count") or 0) > 0


def _stage_wants_bgm(goal: str, project: dict[str, Any]) -> bool:
    g = goal.lower()
    if any(k in g for k in ("不要bgm", "不要 bgm", "不要音乐", "不要配乐", "no bgm", "no music", "visual only", "visual-only")):
        return False
    if any(k in g for k in ("bgm", "音乐", "配乐", "music", "audio")):
        return True
    return bool(project.get("has_bgm"))


def _stage_wants_weather(goal: str, project: dict[str, Any]) -> bool:
    g = goal.lower()
    if any(k in g for k in ("不要天气", "无天气", "no weather")):
        return False
    if any(k in g for k in ("雨", "雪", "樱", "火星", "沙暴", "雷", "雾", "天气", "rain", "snow", "weather", "petal", "ember")):
        return True
    wt = str(project.get("weather_type") or "none").lower()
    return wt not in ("", "none")


def _stage_wants_weather_only(goal: str, project: dict[str, Any]) -> bool:
    g = goal.lower()
    weather_hit = any(k in g for k in ("天气", "下雨", "下雪", "雨", "雪", "樱", "沙暴", "雾", "火星", "weather", "rain", "snow"))
    keep_stage = any(k in g for k in (
        "保留这张图", "保留原图", "不改画面", "不重建画面", "不换图", "只改天气", "只想把天气", "只换天气",
        "keep this stage", "keep layers", "only change weather", "weather only",
    ))
    return weather_hit and keep_stage


# Deterministic Fighter & Move Catalog for Intent Resolution (E01-E04)
VANILLA_FIGHTER_ALIASES: list[dict[str, Any]] = [
    {"slot": 3, "slug": "yusuke", "name_zh": "浦饭幽助", "name_en": "Yusuke Urameshi", "aliases": ("浦饭幽助", "浦饭", "幽助", "yusuke")},
    {"slot": 4, "slug": "hiei", "name_zh": "飞影", "name_en": "Hiei", "aliases": ("飞影", "hiei")},
    {"slot": 1, "slug": "kurama", "name_zh": "藏马", "name_en": "Kurama", "aliases": ("藏马", "妖狐", "kurama")},
    {"slot": 2, "slug": "kuwabara", "name_zh": "桑原和真", "name_en": "Kazuma Kuwabara", "aliases": ("桑原和真", "桑原", "kuwabara")},
    {"slot": 0, "slug": "genkai", "name_zh": "幻海", "name_en": "Genkai", "aliases": ("幻海", "genkai")},
    {"slot": 5, "slug": "sensui", "name_zh": "仙水忍", "name_en": "Shinobu Sensui", "aliases": ("仙水忍", "仙水", "sensui")},
    {"slot": 10, "slug": "toguro", "name_zh": "户愚吕弟", "name_en": "Younger Toguro", "aliases": ("户愚吕弟", "户愚吕(弟)", "户愚吕", "younger toguro", "toguro")},
    {"slot": 6, "slug": "jin", "name_zh": "阵", "name_en": "Jin", "aliases": ("风使阵", "阵", "jin")},
    {"slot": 7, "slug": "itsuki", "name_zh": "树", "name_en": "Itsuki", "aliases": ("暗扶树", "树", "itsuki")},
    {"slot": 8, "slug": "elder_toguro", "name_zh": "户愚吕兄", "name_en": "Elder Toguro", "aliases": ("户愚吕兄", "户愚吕(兄)", "elder toguro")},
    {"slot": 9, "slug": "chu", "name_zh": "酎", "name_en": "Chu", "aliases": ("醉拳酎", "酎", "chu")},
]

MOVE_CATALOG_SPECS: list[dict[str, Any]] = [
    {
        "anim_id": 130,
        "input": "5A",
        "name_zh": "站立重拳",
        "name_en": "Standing Heavy Punch",
        "exact_aliases": ("站立重拳", "站立重攻击", "站重拳", "站重", "重拳", "5a", "standing heavy", "heavy punch"),
    },
    {
        "anim_id": 128,
        "input": "5B",
        "name_zh": "站立轻拳",
        "name_en": "Standing Light Punch",
        "exact_aliases": ("站立轻拳", "站立轻攻击", "站轻拳", "站轻", "轻拳", "5b", "standing light", "light punch", "jab"),
    },
    {
        "anim_id": 134,
        "input": "2A",
        "name_zh": "蹲下重拳/重扫腿",
        "name_en": "Crouching Heavy / Sweep",
        "exact_aliases": ("蹲重拳", "蹲下重拳", "蹲下重攻击", "蹲重", "下重", "蹲下重扫腿", "下扫腿", "2a", "crouching heavy", "crouch heavy", "sweep"),
    },
    {
        "anim_id": 132,
        "input": "2B",
        "name_zh": "蹲下轻拳",
        "name_en": "Crouching Light",
        "exact_aliases": ("蹲轻拳", "蹲下轻拳", "蹲下轻攻击", "蹲轻", "下轻", "2b", "crouching light", "crouch light"),
    },
    {
        "anim_id": 131,
        "input": "6A",
        "name_zh": "前重踢/突进重击",
        "name_en": "Forward Heavy Kick",
        "exact_aliases": ("前重踢", "前重拳", "前重", "6a", "forward heavy"),
    },
    {
        "anim_id": 129,
        "input": "6B",
        "name_zh": "近身二段重击",
        "name_en": "Close Multi-Hit",
        "exact_aliases": ("近身二段", "二段重击", "6b", "forward light", "close multi"),
    },
    {
        "anim_id": 144,
        "input": "jB",
        "name_zh": "空中轻攻击",
        "name_en": "Air Light Attack",
        "exact_aliases": ("空中轻", "跳轻", "jb", "air light"),
    },
    {
        "anim_id": 149,
        "input": "jA",
        "name_zh": "空中重攻击",
        "name_en": "Air Heavy Attack",
        "exact_aliases": ("空中重", "跳重", "ja", "air heavy"),
    },
    {
        "anim_id": 184,
        "input": "Throw",
        "name_zh": "近身投技",
        "name_en": "Throw",
        "exact_aliases": ("投技", "近身投技", "抓人", "摔技", "throw"),
    },
]

_MOVE_BY_ID: dict[int, dict[str, Any]] = {m["anim_id"]: m for m in MOVE_CATALOG_SPECS}
_FIGHTER_BY_SLOT: dict[int, dict[str, Any]] = {f["slot"]: f for f in VANILLA_FIGHTER_ALIASES}


def _match_moves_in_text(text: str) -> list[dict[str, Any]]:
    """Extract referenced moves from a text snippet, preferring more-specific compound phrases first."""
    low = str(text or "").strip().lower()
    if not low:
        return []
    # Check explicit #NNN references first
    import re as _re
    matched_ids: list[int] = []
    for m in _re.finditer(r"#(\d{1,3})\b", low):
        aid = int(m.group(1))
        if aid in _MOVE_BY_ID and aid not in matched_ids:
            matched_ids.append(aid)

    # Order aliases longest-first so "蹲重拳" matches #134 before "重拳" matches #130!
    alias_pairs: list[tuple[str, int]] = []
    for spec in MOVE_CATALOG_SPECS:
        for al in spec["exact_aliases"]:
            alias_pairs.append((al.lower(), spec["anim_id"]))
    alias_pairs.sort(key=lambda x: len(x[0]), reverse=True)

    masked = low
    for al, aid in alias_pairs:
        if len(al) <= 2 and al.isascii():
            # Word-boundary match for short tokens like 5a/5b/2a/2b
            pat = _re.compile(rf"(?<![a-z0-9]){_re.escape(al)}(?![a-z0-9])")
            if pat.search(masked):
                if aid not in matched_ids:
                    matched_ids.append(aid)
                masked = pat.sub(" " * len(al), masked)
        else:
            if al in masked:
                if aid not in matched_ids:
                    matched_ids.append(aid)
                masked = masked.replace(al, " " * len(al))
    return [_MOVE_BY_ID[i] for i in matched_ids]


def _match_fighters_in_text(text: str) -> list[dict[str, Any]]:
    """Extract all mentioned vanilla fighters (longest alias first, masking matched spans)."""
    low = str(text or "").strip().lower()
    if not low:
        return []
    pairs: list[tuple[str, dict[str, Any]]] = []
    for f in VANILLA_FIGHTER_ALIASES:
        for al in f["aliases"]:
            pairs.append((al.lower(), f))
    pairs.sort(key=lambda x: len(x[0]), reverse=True)
    masked = low
    found: list[dict[str, Any]] = []
    seen_slots: set[int] = set()
    for al, f in pairs:
        if al in masked:
            if f["slot"] not in seen_slots:
                seen_slots.add(f["slot"])
                found.append(f)
            masked = masked.replace(al, " " * len(al))
    return found


def _match_fighter_in_text(text: str) -> dict[str, Any] | None:
    fighters = _match_fighters_in_text(text)
    return fighters[0] if fighters else None


ASPECT_LABELS: dict[str, dict[str, str]] = {
    "startup": {"zh": "起手/前摇", "en": "startup"},
    "recovery": {"zh": "收招/后摇", "en": "recovery"},
    "active": {"zh": "有效帧/持续判定", "en": "active frames"},
    "damage": {"zh": "伤害数值", "en": "damage"},
    "hitbox": {"zh": "判定范围/攻击框", "en": "hitbox / range"},
}

_CLAUSE_SPLIT_RE = None
_PROTECT_MARKERS: tuple[str, ...] = (
    "不要再改", "不要改", "不要动", "别再改", "别改", "别动",
    "不改", "不动", "保持原样", "保持不变", "不变", "维持",
    "现在刚好", "已经刚好", "刚好", "已经满意", "满意", "保留", "原样",
    "don't touch", "do not touch", "don't change", "do not change",
    "keep", "unchanged", "preserve", "already good", "leave untouched",
)

_ASPECT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "startup": ("起手", "前摇", "出招快", "出招慢", "出招变快", "出招变慢", "出招速度", "出招缩短", "出招提前", "startup", "windup", "faster startup", "quicker startup"),
    "recovery": ("收招", "后摇", "收不回来", "打空后", "早点防御", "恢复慢", "恢复快", "恢复时间", "恢复手感", "打空恢复", "收招恢复", "recovery", "endlag", "whiff recovery"),
    "active": ("有效帧", "持续帧", "攻击帧", "active frame", "active frames"),
    "damage": ("伤害", "攻击力", "扣血", "威力", "打人疼", "damage", "dmg"),
    "hitbox": ("判定范围", "判定框", "攻击框", "攻击范围", "范围", "手短", "打得更远", "距离", "hitbox", "reach", "range"),
}

_ALL_FRAMES_PROTECT_KWS: tuple[str, ...] = (
    "任何帧数", "所有帧数", "全部帧数", "全部帧", "所有帧", "任何帧",
    "动作和帧数", "关键帧",
    "不改帧数", "不要改帧数", "不要动帧数", "别改帧数", "别动帧数", "不动帧数",
    "帧数不变", "帧数不动", "帧数保持不变", "帧数保持原样",
    "不要改任何帧", "不要动任何帧", "别改任何帧", "别动任何帧",
    "all frames", "any frames", "frames unchanged", "no frame changes",
    "don't change frames", "do not change frames", "keep all frames",
)

_PROTECTED_FIELD_KEYWORDS: dict[str, tuple[str, ...]] = {
    "chip_stun": ("削血/眩晕", "削血和眩晕", "削血与眩晕", "削血", "眩晕", "磨血", "晕值", "chip_stun", "chip damage", "stun"),
    "hit_prop": ("命中属性", "击中属性", "打击属性", "hit_prop", "hit property"),
    "hit_flag": ("命中标志", "受击标志", "受击属性", "击飞属性", "hit_flag", "hit flag"),
    "attack_boxes": ("攻击框", "攻击判定框", "attack_box", "attack_boxes"),
    "hurtboxes": ("受击框", "被击框", "hurtbox", "hurtboxes"),
    "guard_boxes": ("防御框", "guard_box", "guard_boxes"),
    "pushbox": ("挤推框", "碰撞框", "pushbox"),
    "meta_slot": ("精灵帧槽", "精灵槽", "meta_slot"),
    "offset": ("位移偏移", "帧位移", "dx", "dy"),
}

PROTECTED_FIELD_LABELS: dict[str, str] = {
    "chip_stun": "削血/眩晕 (attack_hdr.chip_stun)",
    "hit_prop": "命中属性 (attack_hdr.hit_prop)",
    "hit_flag": "命中标志 (attack_hdr.hit_flag)",
    "attack_boxes": "攻击框 (attack_boxes)",
    "hurtboxes": "受击框 (hurtboxes)",
    "guard_boxes": "防御框 (guard_boxes)",
    "pushbox": "挤推框 (pushbox)",
    "meta_slot": "精灵槽 (meta_slot)",
    "offset": "位移偏移 (dx/dy)",
}

_STRICT_WHITELIST_GOAL_KWS: tuple[str, ...] = (
    "只改", "只把", "仅改", "仅把", "只调", "仅调", "只动", "仅动",
    "只增加", "只减少", "只提高", "只降低", "只加", "只减",
    "only change", "only edit", "only modify", "only adjust",
)

_STRICT_WHITELIST_PRESERVE_KWS: tuple[str, ...] = (
    "其他任何属性", "其余任何属性", "其它任何属性",
    "其他属性", "其余属性", "其它属性",
    "其他设置", "其余设置", "其它设置",
    "其他参数", "其余参数", "其它参数",
    "其他都不动", "其他不动", "其余不动", "其他不变", "其余不变",
    "不要改其他", "别改其他", "不要动其他", "别动其他",
    "all other", "nothing else", "other properties", "other attributes",
)

_UNVERIFIABLE_RUNTIME_EFFECT_KWS: dict[str, str] = {
    "眩晕": "配置项 削血/眩晕 (attack_hdr.chip_stun) 已独立核对，但实机眩晕积累/晕厥状态尚未单独实测",
    "削血": "配置项 削血/眩晕 (attack_hdr.chip_stun) 已独立核对，但防御削血量尚未单独实测",
    "stun": "Config field attack_hdr.chip_stun is verified, but runtime stun buildup is not separately measured",
    "chip": "Config field attack_hdr.chip_stun is verified, but runtime guard chip damage is not separately measured",
}

_FRAME_META_KEYWORDS: tuple[str, ...] = _ALL_FRAMES_PROTECT_KWS

_UNSUPPORTED_SKILL_KEYWORDS: tuple[str, ...] = (
    "霸体", "无敌帧", "无敌", "瞬移", "分身", "当身", "弹反", "时间暂停", "时停",
    "新必杀", "加一招", "加个必杀", "加新招", "新增招式", "飞行道具", "发波",
    "super armor", "teleport", "counter stance", "time stop", "new special",
)

_UNSUPPORTED_ART_KEYWORDS: tuple[str, ...] = (
    "高清贴图", "换贴图", "重画贴图", "换服装", "穿外套", "长外套", "换装", "皮肤", "换皮",
    "hd skin", "reskin", "outfit", "costume",
)


def _split_clauses(text: str) -> list[str]:
    import re as _re
    raw = str(text or "").strip()
    if not raw:
        return []
    # Split on sentence/clause punctuation and contrastive conjunctions, and also before inline protect phrases
    parts = _re.split(r"[，,。.;；!\n]+", raw)
    out: list[str] = []
    for p in parts:
        p = p.strip()
        if not p:
            continue
        sub1 = _re.split(r"(?:但是|不过|但|而)", p)
        for s1 in sub1:
            s1 = s1.strip()
            if not s1:
                continue
            # Only split before a prefix-negator when an explicit aspect/frame target follows it;
            # NEVER split before suffix predicates like "伤害保持不变" / "收招保持原样" / "收招不要动"!
            sub2 = _re.split(
                r"(?=(?:不要再改|不要改|不要动|别再改|别改|别动)[^，,。.;；!\n]*(?:起手|前摇|收招|后摇|伤害|攻击力|判定|有效帧|帧))",
                s1,
            )
            for s2 in sub2:
                s2 = s2.strip()
                if s2:
                    out.append(s2)
    return out


def _detect_aspects_in_clause(cl_low: str) -> list[str]:
    found: list[str] = []
    for asp, kws in _ASPECT_KEYWORDS.items():
        if any(k in cl_low for k in kws):
            found.append(asp)
    return found


_TOTAL_DURATION_INVARIANT_KWS: tuple[str, ...] = (
    "总时长不变", "总帧数不变", "总帧不变", "总长度不变", "总时间不变",
    "total frames unchanged", "keep total frames", "same total frames", "keep total duration",
)


def _clause_protects_all_frames(cl_low: str, detected_asps: list[str]) -> bool:
    """Return True ONLY for explicit full-frame protection; NEVER expand '有效帧' into all frames!"""
    if any(k in cl_low for k in _ALL_FRAMES_PROTECT_KWS):
        return True
    has_specific_phase = any(a in ("startup", "active", "recovery") for a in detected_asps)
    if not has_specific_phase and any(k in cl_low for k in ("帧数", "frames")):
        return True
    return False


def _detect_protected_fields_in_clause(cl_low: str) -> list[str]:
    found: list[str] = []
    for fkey, kws in _PROTECTED_FIELD_KEYWORDS.items():
        if any(k in cl_low for k in kws):
            found.append(fkey)
    return found


def _parse_cn_or_int(tok: str | None) -> int | None:
    if tok is None:
        return None
    s = str(tok).strip()
    if not s:
        return None
    if s.isdigit():
        return int(s)
    digits = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
    if s in digits:
        return digits[s]
    if s == "十":
        return 10
    if "十" in s:
        parts = s.split("十", 1)
        tens = digits.get(parts[0], 1) if parts[0] else 1
        ones = digits.get(parts[1], 0) if parts[1] else 0
        if (not parts[0] or parts[0] in digits) and (not parts[1] or parts[1] in digits):
            return tens * 10 + ones
    return None


def _strip_non_value_numbers(cl_low: str) -> str:
    import re as _re
    s = cl_low
    s = _re.sub(r"#\d+\b", " ", s)
    s = _re.sub(r"\b(?:[123456789][abc]|j[abc]|68000|[12]p|v\d+|r\d+(?:-[0-9a-f]+)?)\b", " ", s)
    s = _re.sub(r"第[一二三四五六七八九十\d]+[轮版回次招帧个]", " ", s)
    return s


def _extract_action_details(cl_raw: str, aspect: str = "") -> dict[str, Any]:
    """Parse exact absolute targets ('从16改成18' / '改到18' / '调为18'), relative deltas ('+2' / '再加一点'),
    and detect explicit-but-unparsed numeric goals so we NEVER degrade to 'any change passes'."""
    import re as _re
    raw = str(cl_raw or "").strip()
    cl_low = raw.lower()
    default_unit = "damage" if aspect == "damage" else ("frames" if aspect in ("startup", "active", "recovery") else "")
    num_pat = r"(\d+|[零一二两三四五六七八九十]+)"

    # 0. Guard FIRST against fractional / approximate / percentage / multiplier numeric expressions (R5-06)
    #    e.g. "差不多18点半左右", "18.5点", "加15%", "伤害翻倍" — NEVER misparse "差不多18" as "+18"!
    cleaned_0 = _strip_non_value_numbers(cl_low)
    has_approx_or_frac = bool(
        _re.search(r"\d+\.\d+", cleaned_0)
        or any(k in cleaned_0 for k in ("点半", "帧半", "差不多", "大概", "大约", "左右", "翻倍", "双倍", "减半", "一半", "百分", "%"))
    )
    has_any_num_0 = bool(
        _re.search(r"\d", cleaned_0)
        or _re.search(r"[一二两三四五六七八九十]+(?:点|帧|%|倍|半)", cleaned_0)
        or any(k in cleaned_0 for k in ("翻倍", "双倍", "减半", "一半"))
    )
    if has_approx_or_frac and has_any_num_0:
        return {
            "value_mode": "unparsed_numeric",
            "expected_start_value": None,
            "target_value": None,
            "direction": "",
            "amount": None,
            "signed_delta": None,
            "unit": default_unit,
            "explicit_numeric_intent": True,
            "numeric_parse_ok": False,
        }

    # 1. Explicit absolute range: "从 16 改成 18" / "由16调为18" / "from 16 to 18"
    m_range = _re.search(
        rf"(?:从|由)\s*{num_pat}\s*(?:点|伤害|帧|f\b)?\s*(?:改成|改到|改为|调成|调到|调为|变成|变为|设为|设定为|提到|升到|降到|减到|加到|到|至|->|→)\s*{num_pat}\s*(?:点|伤害|帧|f\b)?",
        cl_low,
    ) or _re.search(r"\bfrom\s+(\d+)\s*(?:pts?|f|frames?)?\s*(?:to|->)\s*(\d+)\b", cl_low)
    if m_range:
        v_from = _parse_cn_or_int(m_range.group(1))
        v_to = _parse_cn_or_int(m_range.group(2))
        if v_from is not None and v_to is not None:
            sd = v_to - v_from
            d = "increase" if sd > 0 else ("decrease" if sd < 0 else "unchanged")
            u = default_unit or ("frames" if any(k in cl_low for k in ("帧", "frame")) else ("damage" if any(k in cl_low for k in ("伤害", "点", "扣血", "攻击力", "dmg", "damage")) else "units"))
            return {
                "value_mode": "absolute",
                "expected_start_value": v_from,
                "target_value": v_to,
                "direction": d,
                "amount": abs(sd),
                "signed_delta": sd,
                "unit": u,
                "explicit_numeric_intent": True,
                "numeric_parse_ok": True,
            }

    # 2. Explicit absolute target without start: "改到 18" / "调为 18" / "改成 18" / "设为 18" / "加到 18" / "set to 18"
    m_abs = _re.search(
        rf"(?:改成|改到|改为|调成|调到|调为|变成|变为|设为|设定为|提到|升到|降到|减到|加到)\s*{num_pat}\s*(?:点|伤害|帧|f\b)?",
        cl_low,
    ) or _re.search(r"\b(?:set|change|adjust|make)\b[^0-9]{0,24}\bto\s+(\d+)\b", cl_low)
    if m_abs:
        v_to = _parse_cn_or_int(m_abs.group(1))
        if v_to is not None:
            u = default_unit or ("frames" if any(k in cl_low for k in ("帧", "frame")) else ("damage" if any(k in cl_low for k in ("伤害", "点", "扣血", "攻击力", "dmg", "damage")) else "units"))
            return {
                "value_mode": "absolute",
                "expected_start_value": None,
                "target_value": v_to,
                "direction": "set",
                "amount": None,
                "signed_delta": None,
                "unit": u,
                "explicit_numeric_intent": True,
                "numeric_parse_ok": True,
            }

    # 3. Relative delta ("加两点" / "再加一点" / "减两点" / "快两帧" / "缩短2帧" / "+2" / "-2")
    dec_kws = ("缩短", "减少", "减低", "削弱", "削减", "下调", "降低", "减", "快", "提早", "提前", "少", "shorten", "faster", "reduce", "decrease", "minus", "lower", "-")
    inc_kws = ("加长", "延长", "增加", "提高", "提升", "加上", "加强", "拉长", "变大", "加", "增", "多", "慢", "延后", "lengthen", "increase", "add", "plus", "slower", "higher", "buff", "+")
    direction = ""
    dec_pos = min((cl_low.find(k) for k in dec_kws if k in cl_low), default=10**9)
    inc_pos = min((cl_low.find(k) for k in inc_kws if k in cl_low), default=10**9)
    if dec_pos < 10**9 or inc_pos < 10**9:
        direction = "decrease" if dec_pos <= inc_pos else "increase"

    amount: int | None = None
    unit = ""
    if direction:
        m_vf = _re.search(
            rf"(?:缩短|减少|变快|提前|提早|快|少|减|延长|加长|增加|拉长|变慢|慢|多|加|faster|shorter|slower|longer|reduce|increase|minus|plus|[+-])\s*{num_pat}\s*(?:帧|f\b|frames?)",
            cl_low,
        )
        if m_vf:
            amount = _parse_cn_or_int(m_vf.group(1))
            unit = "frames"
        else:
            m_d = _re.search(rf"(?:再加|再减|增加|减少|提高|降低|削弱|削减|下调|提升|加上|加强|加|减|多|少|\+|-)\s*{num_pat}\s*(?:点|伤害|dmg|hp)?", cl_low)
            if m_d:
                amount = _parse_cn_or_int(m_d.group(1))
                unit = default_unit or ("damage" if any(k in cl_low for k in ("伤害", "点", "扣血", "攻击力", "dmg", "damage")) else ("frames" if any(k in cl_low for k in ("帧", "frame")) else "units"))
            else:
                m_f = _re.search(rf"{num_pat}\s*(?:帧|f\b|frames?)", cl_low)
                if m_f:
                    amount = _parse_cn_or_int(m_f.group(1))
                    unit = "frames"
                else:
                    m_d2 = _re.search(rf"{num_pat}\s*点(?:伤害)?", cl_low)
                    if m_d2:
                        amount = _parse_cn_or_int(m_d2.group(1))
                        unit = "damage"
        if amount is not None:
            sd = -int(amount) if direction == "decrease" else int(amount)
            return {
                "value_mode": "relative",
                "expected_start_value": None,
                "target_value": None,
                "direction": direction,
                "amount": int(amount),
                "signed_delta": sd,
                "unit": unit or default_unit,
                "explicit_numeric_intent": True,
                "numeric_parse_ok": True,
            }

    # 4. Guard: detect explicit numeric wording that failed to parse into structured numbers (R5-06)
    cleaned = _strip_non_value_numbers(cl_low)
    has_unparsed_num = bool(
        _re.search(r"\d+(?:\.\d+)?", cleaned)
        or _re.search(r"[一二两三四五六七八九十]+(?:点|帧|%|倍|半)", cleaned)
        or any(k in cleaned for k in ("翻倍", "双倍", "减半", "一半", "百分", "%", "点半", "帧半", "倍"))
    )
    if has_unparsed_num:
        return {
            "value_mode": "unparsed_numeric",
            "expected_start_value": None,
            "target_value": None,
            "direction": direction,
            "amount": None,
            "signed_delta": None,
            "unit": default_unit,
            "explicit_numeric_intent": True,
            "numeric_parse_ok": False,
        }

    return {
        "value_mode": "direction_only" if direction else "",
        "expected_start_value": None,
        "target_value": None,
        "direction": direction,
        "amount": None,
        "signed_delta": None,
        "unit": default_unit,
        "explicit_numeric_intent": False,
        "numeric_parse_ok": True,
    }


def _extract_change_delta(cl_low: str) -> tuple[str, int | None, str]:
    det = _extract_action_details(cl_low)
    return str(det.get("direction") or ""), det.get("amount"), str(det.get("unit") or "")


def _format_action_brief(act: dict[str, Any], *, en: bool = False) -> str:
    asp = str(act.get("aspect") or "")
    lbl = (ASPECT_LABELS.get(asp) or {}).get("en" if en else "zh", asp)
    d = str(act.get("direction") or "")
    amt = act.get("amount")
    unit = str(act.get("unit") or "")
    v_start = act.get("expected_start_value")
    v_target = act.get("target_value")
    u_zh = "帧" if unit in ("frames", "帧") else ("点" if unit in ("damage", "点") else "")
    u_en = "f" if unit in ("frames", "帧") else (" pts" if unit in ("damage", "点") else "")

    if v_target is not None:
        if v_start is not None:
            return f"{lbl} ({v_start} -> {v_target}{u_en})" if en else f"{lbl}（{v_start} → {v_target}{u_zh}）"
        return f"{lbl} (set to {v_target}{u_en})" if en else f"{lbl}（目标 {v_target}{u_zh}）"

    if act.get("explicit_numeric_intent") and not act.get("numeric_parse_ok", True):
        return f"{lbl} (numeric target needs clarification)" if en else f"{lbl}（数值目标待澄清）"

    if en:
        if d == "decrease" and amt is not None:
            return f"{lbl} (-{amt}{u_en})"
        if d == "increase" and amt is not None:
            return f"{lbl} (+{amt}{u_en})"
        return lbl
    if d == "decrease" and amt is not None:
        return f"{lbl}（减少 {amt}{u_zh}）" if asp == "damage" else f"{lbl}（缩短 {amt}{u_zh}）"
    if d == "increase" and amt is not None:
        return f"{lbl}（增加 {amt}{u_zh}）"
    if d == "decrease":
        return f"{lbl}（降低）" if asp == "damage" else f"{lbl}（缩短）"
    if d == "increase":
        return f"{lbl}（提高）" if asp == "damage" else f"{lbl}（加长）"
    return lbl


def parse_modification_spec(
    goal: str,
    preserve: str | list[str] = "",
    *,
    explicit_aspect: str = "",
) -> dict[str, Any]:
    """Parse player intent into structured multi-action target spec, protected aspects & named fields,
    strict whitelist, absolute target values, constraints & unsupported flags (A2, B02, B04, R5)."""
    goal_s = str(goal or "").strip()
    preserve_s = "；".join(_normalize_list(preserve)) if not isinstance(preserve, str) else preserve.strip()

    target_aspects: list[str] = []
    actions: list[dict[str, Any]] = []
    protected_aspects: list[str] = []
    protected_fields: list[str] = []
    protected_notes: list[str] = []
    unverifiable_runtime_notes: list[str] = []
    total_frames_unchanged = False
    explicit_frames_unchanged = False
    direction = ""
    amount: int | None = None
    unit = ""
    unsupported_reason = ""
    suggested_route = ""

    def _add_uniq(lst: list[str], item: str) -> None:
        if item and item not in lst:
            lst.append(item)

    def _record_action(asp: str, det: dict[str, Any], cl: str) -> None:
        eff_u = str(det.get("unit") or "") or ("damage" if asp == "damage" else ("frames" if asp in ("startup", "active", "recovery") else ""))
        d_cl = str(det.get("direction") or "")
        amt_cl = det.get("amount")
        sd_cl = det.get("signed_delta")
        v_start = det.get("expected_start_value")
        v_target = det.get("target_value")
        v_mode = str(det.get("value_mode") or "")
        exp_num = bool(det.get("explicit_numeric_intent"))
        parse_ok = bool(det.get("numeric_parse_ok", True))
        if sd_cl is None and amt_cl is not None and d_cl in ("increase", "decrease"):
            sd_cl = -int(amt_cl) if d_cl == "decrease" else int(amt_cl)

        for ex in actions:
            if ex["aspect"] == asp:
                if v_target is not None and ex.get("target_value") is None:
                    ex["target_value"] = v_target
                    ex["value_mode"] = "absolute"
                    ex["numeric_parse_ok"] = True
                    ex["explicit_numeric_intent"] = True
                if v_start is not None and ex.get("expected_start_value") is None:
                    ex["expected_start_value"] = v_start
                if d_cl and not ex.get("direction"):
                    ex["direction"] = d_cl
                if amt_cl is not None and ex.get("amount") is None:
                    ex["amount"] = amt_cl
                if sd_cl is not None and ex.get("signed_delta") is None:
                    ex["signed_delta"] = sd_cl
                if eff_u and not ex.get("unit"):
                    ex["unit"] = eff_u
                if ex.get("amount") is not None and ex.get("direction") in ("increase", "decrease") and ex.get("signed_delta") is None:
                    ex["signed_delta"] = -int(ex["amount"]) if ex["direction"] == "decrease" else int(ex["amount"])
                if v_mode and not ex.get("value_mode"):
                    ex["value_mode"] = v_mode
                if exp_num and not parse_ok and ex.get("target_value") is None and ex.get("signed_delta") is None:
                    ex["explicit_numeric_intent"] = True
                    ex["numeric_parse_ok"] = False
                return
        actions.append({
            "aspect": asp,
            "value_mode": v_mode,
            "expected_start_value": v_start,
            "target_value": v_target,
            "direction": d_cl,
            "amount": amt_cl,
            "unit": eff_u,
            "signed_delta": sd_cl,
            "explicit_numeric_intent": exp_num,
            "numeric_parse_ok": parse_ok,
            "clause": cl,
        })

    # 1. Clause-by-clause polarity analysis on goal
    last_mentioned: list[str] = []
    for cl in _split_clauses(goal_s):
        low = cl.lower()
        # B04: Total-duration invariant ("总时长不变" / "总帧数不变") is a tradeoff constraint, NOT a ban on editing startup/recovery!
        if any(k in low for k in _TOTAL_DURATION_INVARIANT_KWS):
            total_frames_unchanged = True
            protected_notes.append(cl)
            continue

        asps = _detect_aspects_in_clause(low)
        pfields = _detect_protected_fields_in_clause(low)
        is_protect = any(m in low for m in _PROTECT_MARKERS)
        if is_protect:
            protected_notes.append(cl)
            for a in asps:
                _add_uniq(protected_aspects, a)
            for pf in pfields:
                _add_uniq(protected_fields, pf)
            protects_all_frames = _clause_protects_all_frames(low, asps)
            if protects_all_frames:
                explicit_frames_unchanged = True
                for a in ("frames", "startup", "active", "recovery"):
                    _add_uniq(protected_aspects, a)
            if (
                not asps
                and not pfields
                and not protects_all_frames
                and last_mentioned
                and any(m in low for m in ("不要再改", "不要改", "不要动", "别改", "别动", "保持原样", "保持不变"))
            ):
                for a in last_mentioned:
                    _add_uniq(protected_aspects, a)
            if any(k in low for k in ("不加新招", "不要加新招", "不新增招", "no new move")):
                _add_uniq(protected_aspects, "no_new_moves")
            continue

        # Active edit clause — parse absolute targets AND relative deltas per aspect!
        if asps:
            last_mentioned = list(asps)
            for a in asps:
                det = _extract_action_details(cl, aspect=a)
                _add_uniq(target_aspects, a)
                _record_action(a, det, cl)
                if det.get("direction") and not direction:
                    direction = str(det["direction"])
                if det.get("amount") is not None and amount is None:
                    amount = int(det["amount"])
                if det.get("unit") and not unit:
                    unit = str(det["unit"])
        else:
            det = _extract_action_details(cl)
            has_val = bool(det.get("direction") or det.get("amount") is not None or det.get("target_value") is not None or (det.get("explicit_numeric_intent") and not det.get("numeric_parse_ok", True)))
            if has_val and last_mentioned:
                # Handle comma-separated follow-up clauses like "只改幽助站立重拳的伤害，加两点" or "只改伤害，从16改成18"
                for a in last_mentioned:
                    _record_action(a, _extract_action_details(cl, aspect=a), cl)
            elif has_val and actions:
                prev_a = actions[-1]["aspect"]
                if not actions[-1].get("direction") or (actions[-1].get("amount") is None and actions[-1].get("target_value") is None):
                    _record_action(prev_a, _extract_action_details(cl, aspect=prev_a), cl)
            if det.get("direction") and not direction:
                direction = str(det["direction"])
            if det.get("amount") is not None and amount is None:
                amount = int(det["amount"])
            if det.get("unit") and not unit:
                unit = str(det["unit"])

        # Check unsupported intents ONLY in active edit clauses (never in protect clauses like "不加新招"!)
        if not unsupported_reason:
            if any(k in low for k in _UNSUPPORTED_ART_KEYWORDS):
                unsupported_reason = "该需求属于角色外观/服装换皮，请切到【换外观（高清工坊）】路线完成，不会误改招式帧数。"
                suggested_route = "hd_skin"
            elif any(k in low for k in _UNSUPPORTED_SKILL_KEYWORDS):
                unsupported_reason = "该需求涉及新增招式或特殊战斗机制（如霸体/弹反/瞬移/新必杀），不属于纯招式微调范围，请切到【改原版技能 / Skill-Forge】或【做新角色】。"
                suggested_route = "vanilla_skill_mod"

    # 2. Preserve field ALWAYS adds to protected_aspects & protected_fields (NEVER expanding "有效帧" into all frames!)
    for cl in _split_clauses(preserve_s):
        low = cl.lower()
        protected_notes.append(cl)
        if any(k in low for k in _TOTAL_DURATION_INVARIANT_KWS):
            total_frames_unchanged = True
            continue
        p_asps_cl = _detect_aspects_in_clause(low)
        for a in p_asps_cl:
            _add_uniq(protected_aspects, a)
        for pf in _detect_protected_fields_in_clause(low):
            _add_uniq(protected_fields, pf)
        if _clause_protects_all_frames(low, p_asps_cl):
            explicit_frames_unchanged = True
            for a in ("frames", "startup", "active", "recovery"):
                _add_uniq(protected_aspects, a)
        if any(k in low for k in ("不加新招", "不要加新招", "不新增招", "no new move")):
            _add_uniq(protected_aspects, "no_new_moves")

    # 3. Apply explicit user-selected aspect ONLY if goal itself did not specify a concrete aspect
    exp_a = str(explicit_aspect or "").strip().lower()
    if exp_a and exp_a in ASPECT_LABELS and not target_aspects:
        _add_uniq(target_aspects, exp_a)
        _record_action(exp_a, _extract_action_details(goal_s, aspect=exp_a), goal_s)

    # 4. Detect aspect self-contradictions (e.g. goal edits damage + preserve forbids damage, or edits recovery + preserve forbids all frames)
    aspect_conflicts: list[str] = []
    for a in target_aspects:
        if a in protected_aspects:
            _add_uniq(aspect_conflicts, a)
        elif a in ("startup", "active", "recovery") and "frames" in protected_aspects:
            _add_uniq(aspect_conflicts, a)

    goal_low = goal_s.lower()
    preserve_low = preserve_s.lower()
    combined_low = f"{goal_s} {preserve_s}".lower()
    strict_field_whitelist = bool(
        any(k in goal_low for k in _STRICT_WHITELIST_GOAL_KWS)
        or any(k in preserve_low for k in _STRICT_WHITELIST_PRESERVE_KWS)
    )
    for uk, umsg in _UNVERIFIABLE_RUNTIME_EFFECT_KWS.items():
        if uk in combined_low:
            _add_uniq(unverifiable_runtime_notes, umsg)

    primary_aspect = target_aspects[0] if target_aspects else ""
    preserve_damage = ("damage" not in target_aspects) and (
        "damage" in protected_aspects or len(target_aspects) > 0
    )
    preserve_frames = explicit_frames_unchanged or ("frames" in protected_aspects) or (
        bool(target_aspects)
        and not any(a in ("startup", "active", "recovery") for a in target_aspects)
        and (strict_field_whitelist or bool(protected_aspects))
    )
    damage_target_mode = (
        "runtime_hp_drop"
        if any(k in combined_low for k in ("实机扣血", "实战扣血", "实际扣血", "实际掉血", "掉血量", "runtime hp", "actual hp drop"))
        else "config_damage"
    )
    needs_numeric_clarification = any(
        bool(a.get("explicit_numeric_intent")) and not bool(a.get("numeric_parse_ok", True))
        for a in actions
    )

    return {
        "target_aspects": target_aspects,
        "primary_aspect": primary_aspect,
        "actions": actions,
        "is_multi_aspect": len(target_aspects) >= 2,
        "protected_aspects": protected_aspects,
        "protected_fields": protected_fields,
        "protected_notes": protected_notes,
        "strict_field_whitelist": strict_field_whitelist,
        "unverifiable_runtime_notes": unverifiable_runtime_notes,
        "needs_numeric_clarification": needs_numeric_clarification,
        "aspect_conflicts": aspect_conflicts,
        "direction": direction,
        "amount": amount,
        "unit": unit,
        "constraints": {
            "total_frames_unchanged": total_frames_unchanged,
            "frames_unchanged": preserve_frames,
            "preserve_damage": preserve_damage,
            "strict_field_whitelist": strict_field_whitelist,
        },
        "damage_target_mode": damage_target_mode,
        "preserve_damage": preserve_damage,
        "preserve_frames": preserve_frames,
        "unsupported_in_route": bool(unsupported_reason and not target_aspects),
        "unsupported_reason": unsupported_reason if not target_aspects else "",
        "suggested_route": suggested_route if not target_aspects else "",
    }


def resolve_move_intent(
    goal: str,
    preserve: str | list[str] = "",
    *,
    current_fighter_slot: int | None = None,
    project_fighter_slot: int | None = None,
    project_id: str = "",
    project_name: str = "",
    current_anim_id: int | str | None = None,
    explicit_anim_locked: bool = False,
    explicit_aspect: str = "",
    current_move_values: dict[str, Any] | None = None,
    start_value_mismatch_confirmed: bool = False,
    damage_target_mode: str = "",
) -> dict[str, Any]:
    """Deterministically resolve fighter, target move, modification spec, forbidden items, ambiguity, and conflicts (E01-E04, A1-A2)."""
    goal_s = str(goal or "").strip()
    preserve_s = "；".join(_normalize_list(preserve)) if not isinstance(preserve, str) else preserve.strip()

    edit_spec = parse_modification_spec(goal_s, preserve_s, explicit_aspect=explicit_aspect)
    if damage_target_mode == "runtime_hp_drop":
        edit_spec["damage_target_mode"] = damage_target_mode
    aspect = edit_spec["primary_aspect"]

    goal_fighter = _match_fighter_in_text(goal_s)
    forbidden_fighters = _match_fighters_in_text(preserve_s)
    forbidden_fighter_slots = [f["slot"] for f in forbidden_fighters]

    proj_slot_i = int(project_fighter_slot) if (project_fighter_slot is not None and str(project_fighter_slot).isdigit()) else None
    cur_slot_i = int(current_fighter_slot) if (current_fighter_slot is not None and str(current_fighter_slot).isdigit()) else None
    proj_fighter = _FIGHTER_BY_SLOT.get(proj_slot_i) if proj_slot_i is not None else None

    fighter = goal_fighter
    if fighter is None and cur_slot_i is not None and cur_slot_i in _FIGHTER_BY_SLOT:
        fighter = _FIGHTER_BY_SLOT[cur_slot_i]
    if fighter is None and proj_fighter is not None:
        fighter = proj_fighter

    goal_moves = _match_moves_in_text(goal_s)
    # CRITICAL (E03 / A1): NEVER extract target move from `preserve`! Extract forbidden/protected moves instead.
    forbidden_moves = _match_moves_in_text(preserve_s)
    forbidden_ids = [m["anim_id"] for m in forbidden_moves]

    cur_aid = int(current_anim_id) if (current_anim_id is not None and str(current_anim_id).isdigit()) else None
    cur_move = _MOVE_BY_ID.get(cur_aid) if cur_aid is not None else None

    g_low = goal_s.lower()
    # Generic vague attack phrasing ("出拳有点慢", "拳太慢", "普攻慢") without a specific move
    vague_attack = (
        not goal_moves
        and any(k in g_low for k in ("出拳", "打人", "普攻", "攻击", "出招", "拳", "脚", "punch", "attack", "kick"))
    )

    def _base(
        *,
        status: str,
        conflict_kind: str = "",
        writable: bool = True,
        current_move: dict[str, Any] | None = None,
        requested_move: dict[str, Any] | None = None,
        resolved_move: dict[str, Any] | None = None,
        question: str = "",
        candidates: list[dict[str, Any]] | None = None,
        aspect_choices: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        return {
            "status": status,
            "conflict_kind": conflict_kind,
            "writable": writable,
            "fighter": fighter,
            "project_fighter": proj_fighter,
            "project_id": project_id,
            "project_name": project_name,
            "forbidden_fighter_slots": forbidden_fighter_slots,
            "current_move": current_move,
            "requested_move": requested_move,
            "resolved_move": resolved_move,
            "forbidden_anim_ids": forbidden_ids,
            "aspect": aspect,
            "edit_spec": edit_spec,
            "question": question,
            "candidates": candidates if candidates is not None else [],
            "aspect_choices": aspect_choices if aspect_choices is not None else [],
        }

    # PRIORITY 0 (A1): Fighter ↔ Open Project Mismatch OR Open Project's Fighter is Forbidden in Preserve!
    if proj_fighter is not None:
        target_f_mismatch = (fighter is not None and fighter["slot"] != proj_fighter["slot"])
        proj_f_forbidden = proj_fighter["slot"] in forbidden_fighter_slots
        if target_f_mismatch or proj_f_forbidden:
            req_m = goal_moves[0] if len(goal_moves) == 1 else None
            t_name = fighter["name_zh"] if (fighter and fighter["slot"] != proj_fighter["slot"]) else "目标角色"
            m_suffix = f"的{req_m['name_zh']}（{req_m['input']}）" if req_m else ""
            p_label = f"「{proj_fighter['name_zh']}」" + (f"（{project_id}）" if project_id else "")
            if target_f_mismatch:
                q = f"当前打开的是{p_label}工程，但你想改的是「{t_name}」{m_suffix}。请先为「{t_name}」新建微调草稿或切换到其已有工程，确认前不会改动{proj_fighter['name_zh']}。"
            else:
                q = f"你要求保留「{proj_fighter['name_zh']}」不动，但当前打开的正是{p_label}工程。请先新建或切换到其他角色工程后再生成写入任务。"
            return _base(
                status="conflict",
                conflict_kind="fighter_project_mismatch",
                writable=False,
                current_move=cur_move,
                requested_move=req_m,
                resolved_move=None,
                question=q,
                candidates=[req_m] if req_m else [],
            )

    # PRIORITY 1 (A1): Same-Move Self-Contradiction (goal requests move X AND preserve forbids move X!)
    contradicted_moves = [m for m in goal_moves if m["anim_id"] in forbidden_ids]
    if contradicted_moves:
        cm = contradicted_moves[0]
        return _base(
            status="conflict",
            conflict_kind="same_move_contradiction",
            writable=False,
            current_move=cm,
            requested_move=None,
            resolved_move=None,
            question=f"本轮想改的招式（{cm['name_zh']} {cm['input']}）与「不要动」里的限制互相矛盾。请先明确到底要改哪一招，确认前不会生成写入指令。",
            candidates=[m for m in (_MOVE_BY_ID[128], _MOVE_BY_ID[130], _MOVE_BY_ID[134], _MOVE_BY_ID[131]) if m["anim_id"] not in forbidden_ids],
        )

    # PRIORITY 2 (A2): Aspect Self-Contradiction (e.g. goal edits damage AND preserve forbids damage, or edits startup AND preserve forbids frames)
    if edit_spec["aspect_conflicts"]:
        ca = edit_spec["aspect_conflicts"][0]
        ca_lbl = (ASPECT_LABELS.get(ca) or {}).get("zh", ca)
        req_m = goal_moves[0] if len(goal_moves) == 1 else cur_move
        return _base(
            status="conflict",
            conflict_kind="aspect_contradiction",
            writable=False,
            current_move=cur_move,
            requested_move=req_m,
            resolved_move=None,
            question=f"本轮要求修改「{ca_lbl}」，但保留项同时禁止改动「{ca_lbl}」。请先消除矛盾再生成写入任务。",
            candidates=[req_m] if req_m else [],
        )

    # PRIORITY 2.5 (R5-06): Unparsed explicit numeric target OR start-value mismatch vs current project!
    if edit_spec.get("needs_numeric_clarification"):
        req_m = goal_moves[0] if len(goal_moves) == 1 else cur_move
        return _base(
            status="conflict",
            conflict_kind="numeric_clarification_required",
            writable=False,
            current_move=cur_move,
            requested_move=req_m,
            resolved_move=None,
            question=f"本轮输入包含明确数值要求（「{goal_s}」），但未能解析成确切的目标数值或增减量。请先补充明确数字（例如「从 16 改成 18」或「+2 点」），确认前不会放行任意改动。",
            candidates=[req_m] if req_m else [],
        )

    if isinstance(current_move_values, dict) and current_move_values and not start_value_mismatch_confirmed:
        mismatches: list[dict[str, Any]] = []
        for act in (edit_spec.get("actions") or []):
            v_exp_start = act.get("expected_start_value")
            asp_k = str(act.get("aspect") or "")
            if asp_k == "damage" and edit_spec.get("damage_target_mode") == "runtime_hp_drop":
                continue
            if v_exp_start is not None and asp_k and current_move_values.get(asp_k) is not None:
                actual_v = int(current_move_values[asp_k])
                if actual_v != int(v_exp_start):
                    mismatches.append({
                        "aspect": asp_k,
                        "label": (ASPECT_LABELS.get(asp_k) or {}).get("zh", asp_k),
                        "expected_start": int(v_exp_start),
                        "actual_current": actual_v,
                        "target_value": act.get("target_value"),
                    })
        if mismatches:
            mm = mismatches[0]
            req_m = goal_moves[0] if len(goal_moves) == 1 else cur_move
            van_v = current_move_values.get(f"vanilla_{mm['aspect']}")
            van_note = f"（原版 {van_v}）" if van_v is not None else ""
            res_mm = _base(
                status="conflict",
                conflict_kind="start_value_mismatch",
                writable=False,
                current_move=cur_move,
                requested_move=req_m,
                resolved_move=None,
                question=(
                    f"起点数值不符：你写了「从 {mm['expected_start']} 改成 {mm['target_value']}」，"
                    f"但当前版本该招式的{mm['label']}实际为 {mm['actual_current']}{van_note}。"
                    f"请先确认是以当前值 {mm['actual_current']} 为起点改到 {mm['target_value']}，还是先核对版本再继续。"
                ),
                candidates=[req_m] if req_m else [],
            )
            res_mm["start_value_mismatches"] = mismatches
            return res_mm

    # PRIORITY 3 (A2): Unsupported intent in pure vanilla_tuning route -> surface explicit guidance, NEVER silently turn into recovery!
    if edit_spec["unsupported_in_route"]:
        return _base(
            status="unsupported",
            conflict_kind="unsupported_in_route",
            writable=False,
            current_move=cur_move,
            requested_move=goal_moves[0] if len(goal_moves) == 1 else None,
            resolved_move=None,
            question=edit_spec["unsupported_reason"],
            candidates=[],
        )

    # Case 1: Explicit single target move mentioned in goal
    if len(goal_moves) == 1:
        gm = goal_moves[0]
        # Conflict if current locked/selected move differs from goal move OR current move is explicitly forbidden in preserve
        if cur_aid is not None and cur_aid != gm["anim_id"] and (
            explicit_anim_locked or (cur_aid in forbidden_ids)
        ):
            cur_lbl = f"{cur_move['name_zh']}（{cur_move['input']}）" if cur_move else f"#{cur_aid}"
            req_lbl = f"{gm['name_zh']}（{gm['input']}）"
            return _base(
                status="conflict",
                conflict_kind="move_selection_mismatch",
                writable=False,
                current_move=cur_move,
                requested_move=gm,
                resolved_move=gm,
                question=f"当前选中的是{cur_lbl}。这次改{req_lbl}，并保留{cur_lbl}吗？",
                candidates=[gm, *([cur_move] if cur_move else [])],
                aspect_choices=[
                    {"id": "startup", "label": "出招慢（调起手/前摇）"},
                    {"id": "recovery", "label": "打完收不回来（调收招/后摇）"},
                    {"id": "damage", "label": "调伤害数值"},
                ],
            )
        return _base(
            status="resolved",
            writable=True,
            current_move=gm,
            requested_move=gm,
            resolved_move=gm,
            candidates=[gm],
        )

    # Case 2: Multiple moves mentioned in goal -> ask player to pick
    if len(goal_moves) > 1:
        return _base(
            status="ambiguous",
            writable=False,
            current_move=cur_move,
            question="这段描述提到了多个招式，请先点选这一轮要改的那一招：",
            candidates=goal_moves,
            aspect_choices=[
                {"id": "startup", "label": "出招慢（调起手/前摇）"},
                {"id": "recovery", "label": "打完收不回来（调收招/后摇）"},
                {"id": "damage", "label": "调伤害数值"},
            ],
        )

    # Case 3: Current move is explicitly forbidden in preserve (e.g. "不要再改重拳") with no replacement yet!
    if cur_aid is not None and cur_aid in forbidden_ids:
        cands = [m for m in (_MOVE_BY_ID[128], _MOVE_BY_ID[130], _MOVE_BY_ID[134], _MOVE_BY_ID[131]) if m["anim_id"] not in forbidden_ids]
        return _base(
            status="conflict",
            conflict_kind="move_forbidden",
            writable=False,
            current_move=cur_move,
            question=f"你要求保留 {cur_move['name_zh'] if cur_move else '#' + str(cur_aid)}，请先选择这一轮要改的另一个动作：",
            candidates=cands,
            aspect_choices=[
                {"id": "startup", "label": "出招慢（调起手/前摇）"},
                {"id": "recovery", "label": "打完收不回来（调收招/后摇）"},
                {"id": "damage", "label": "调伤害数值"},
            ],
        )

    # Case 4: Vague attack goal ("出拳有点慢") when player has NOT explicitly locked a move yet -> ask!
    if vague_attack and not explicit_anim_locked:
        return _base(
            status="ambiguous",
            writable=False,
            current_move=cur_move,
            question="你想改的是哪一招、哪一段手感？先点选后再发给 Agent：",
            candidates=[_MOVE_BY_ID[130], _MOVE_BY_ID[128], _MOVE_BY_ID[134], _MOVE_BY_ID[131]],
            aspect_choices=[
                {"id": "startup", "label": "出招慢（缩短前摇）"},
                {"id": "recovery", "label": "打完收不回来（缩短收招）"},
            ],
        )

    # Case 5: Explicitly locked move (e.g. user clicked a move on Target Card or opened an existing project)
    if cur_move is not None and (explicit_anim_locked or (cur_aid is not None and not vague_attack)):
        return _base(
            status="resolved",
            writable=True,
            current_move=cur_move,
            requested_move=cur_move,
            resolved_move=cur_move,
            candidates=[cur_move],
        )

    # Case 6: Unselected (fresh empty workspace, nothing typed yet)
    return _base(
        status="unselected",
        writable=False,
        question="先选定要调整的角色和招式，或在上方写出你想改哪一招。",
        candidates=[_MOVE_BY_ID[130], _MOVE_BY_ID[128], _MOVE_BY_ID[134], _MOVE_BY_ID[131]],
        aspect_choices=[
            {"id": "startup", "label": "出招慢（调前摇）"},
            {"id": "recovery", "label": "打完收不回来（调收招）"},
        ],
    )


def _art_relay_section(route: str, lang: str, studio: str) -> list[str]:
    is_en = lang == "en"
    if route == "hd_skin" or studio == "hd":
        if is_en:
            return [
                "Art Relay Pack (HD Pack Studio — L4 Cel-Anime Skin):",
                "- Reference grid: Export the target fighter's 4x4 reference grid (`/export-ref-grids`) first and lock Sheet 1 + Portrait before drawing remaining sheets.",
                "- Cell order & orientation: Keep the exact 4x4 cell order (row-major left-to-right, top-to-bottom), every pose facing RIGHT, matching the reference silhouette, center, and foot line.",
                "- Background rule (HD Skin): Use a clean flat neutral/keyable backdrop compatible with `use_ref_key=true` (white-clothing-safe so white coats/outfits never lose pixels; do NOT mix with 112x112 pixel-art 10+2 rules).",
                "- Forbidden changes: Do not change pose action silhouette, scale jump between sheets, or add extra border artifacts.",
                "- Handback: After the player returns the generated PNG(s), import via `/poses/import-sheet` (`edge_inset=6, use_ref_key=true`), run `align_vanilla_geometry`, and verify `geometry_audit`.",
            ]
        return [
            "美术接力单（高清工坊 L4 换皮 / 换装专用）：",
            "- 参考底图：先导出目标角色的 4×4 动作参考网格（`/export-ref-grids`），务必先做头像 + Sheet 1 小样让玩家确认，再画其余分页。",
            "- 格子顺序与朝向：严格按 4×4 从左到右、从上到下对齐每格动作，角色统一朝右，保持站位中心与脚底线一致。",
            "- 背景与白衣规则（高清皮肤）：使用干净纯色背景并开启 `use_ref_key=true` 护白衣去底（避免白色外套/衣物被误抠穿洞，也不套用原创像素的 112×112 / 10+2 色板限制）。",
            "- 禁改区域：禁止改动参考动作剪影、禁止跨页忽大忽小、禁止画出格子边框线。",
            "- 回传导入：玩家带回 PNG 后，调用 `/poses/import-sheet`（`edge_inset=6, use_ref_key=true`）切片，再执行 `align_vanilla_geometry` 与 `geometry_audit`（白衣边沿与几何检查）。",
        ]
    if route == "stage" or studio == "stage":
        if is_en:
            return [
                "Art Relay Pack (Stage Studio — 2048x1024 Dual-Plane Arena):",
                "- Reference blueprint: Follow the 2048x1024 safe-zone layout (top 128px HUD clear, back lane floor y=686..790, front lane floor y=790..948).",
                "- Layers: Plane B (far seamless RGB landscape) + Plane A (foreground RGBA with clean transparent/keyable sky so fighters & HUD stay crisp).",
                "- Forbidden changes: Avoid harsh high-contrast clutter behind fighter silhouettes or visible left-right wrap seams.",
                "- Handback: Import Plane B & Plane A into Stage Studio, then run `seamless` and `strip_sky` if needed.",
            ]
        return [
            "美术接力单（地图工坊 2048×1024 双层舞台专用）：",
            "- 构图安全区：按 2048×1024 双层构图（顶部 128px 留给血条 HUD，后线地面 y=686..790，前线主战地面 y=790..948）。",
            "- 图层要求：Plane B（远景无缝 RGB）+ Plane A（前景 RGBA，上部天空干净可抠除，保证人物剪影与 HUD 清晰）。",
            "- 禁改/避坑：避免人物站立区背景过亮/过碎抢镜，避免左右边界明显接缝。",
            "- 回传导入：玩家带回 PNG 后分别导入 Plane B 与 Plane A，再按需执行 `seamless` 与 `strip_sky`。",
        ]
    # Original pixel fighter
    if is_en:
        return [
            "Art Relay Pack (Original Mega Drive 112x112 Pixel Fighter):",
            "- Sample pack FIRST: Generate 5 core poses (Idle, Walk, Heavy Attack, Hurt, Signature Move) for game-resolution preview BEFORE bulk sheets.",
            "- Cell order & orientation: Row-major grid order, every pose facing RIGHT, feet grounded at Y=78, torso centered at X=56.",
            "- Background & palette rule (Original Pixel): Use flat `#FF00FF` magenta or `#00FF00` green backdrop, 1994 cel-pixel style, body constrained to 10+2 colors (keep HUD warm slots idx 3..5 off the body).",
            "- Forbidden changes: No anti-aliased soft glow halos, no inconsistent scale across frames, no stick-figure placeholders.",
            "- Handback: Import returned PNGs using `preset=\"treasure_1994\", lock_scale=True` and check the 112x112 pixel preview.",
        ]
    return [
        "美术接力单（原创 112×112 像素角色专用）：",
        "- 先出小样：先画 5 个关键动作小样（待机、行走、重击、受击、招牌技）放进实机像素比例预览确认，确认后再铺量。",
        "- 格子顺序与朝向：按从左到右、从上到下顺序排布，所有动作统一朝右，躯干居中 X=56、脚底贴齐 Y=78。",
        "- 背景与色板规则（原创像素）：使用纯洋红 `#FF00FF` 或纯绿 `#00FF00` 纯色平底，1994 像素风，角色体表限制在 10+2 色板内（避开 HUD 暖色 idx 3..5）。",
        "- 禁改/避坑：禁止半透明羽化光晕、禁止帧间身高忽大忽小、禁止用火柴人/色块占位。",
        "- 回传导入：玩家带回 PNG 后，使用 `preset=\"treasure_1994\", lock_scale=True` 导入并在 112×112 像素预览中复核。",
    ]


def _build_structured_repair_task(
    payload: dict[str, Any],
    *,
    studio: str,
    lang: str,
    agent_mode: str,
    project: dict[str, Any],
    selection: dict[str, Any],
    studio_url: str,
    capabilities: dict[str, Any],
) -> dict[str, Any]:
    """Render a contradiction-free directed repair task directly from structured acceptance failures (P1-1 / R6-11 / R6-12).

    NEVER passes diagnostic failure text through the generic natural-language wish parser.
    """
    is_en = lang == "en"
    rs = payload.get("repair_spec") if isinstance(payload.get("repair_spec"), dict) else {}
    pid = str(project.get("id") or rs.get("project_id") or "").strip()
    pname = str(project.get("name") or pid or "").strip()
    cur_rev = str(project.get("revision") or rs.get("current_revision") or "").strip()
    base_rev = str(rs.get("baseline_revision") or "").strip()
    base_snap = str(rs.get("baseline_snapshot_id") or "").strip()
    intent_id = str(rs.get("intent_id") or "").strip()

    aid_raw = rs.get("target_anim_id")
    if aid_raw is None or str(aid_raw).strip() == "":
        aid_raw = selection.get("anim_id")
    aid_str = str(aid_raw).strip() if aid_raw is not None and str(aid_raw).strip() != "" else ""
    anim_name = str(rs.get("target_anim_name") or selection.get("anim_name") or "").strip()
    if not anim_name and aid_str.isdigit():
        m_spec = _MOVE_BY_ID.get(int(aid_str))
        if m_spec:
            anim_name = f"{m_spec['name_en']} ({m_spec['input']})" if is_en else f"{m_spec['name_zh']} ({m_spec['input']})"
    target_label = f"#{aid_str}" + (f" ({anim_name})" if anim_name else "") if aid_str else ("target move" if is_en else "目标招式")

    orig_goal = str(rs.get("original_goal") or "").strip()
    damage_fixes = [x for x in (rs.get("damage_fixes") or []) if isinstance(x, dict)]
    field_fixes = [x for x in (rs.get("field_fixes") or []) if isinstance(x, dict)]
    unauth_anims = [x for x in (rs.get("unauthorized_anims") or []) if isinstance(x, dict)]
    keep_values = [x for x in (rs.get("keep_values") or []) if isinstance(x, dict)]
    other_notes = [str(x).strip() for x in (rs.get("other_notes") or []) if str(x).strip()]
    unver_notes = [str(x).strip() for x in (rs.get("unverifiable_runtime_notes") or []) if str(x).strip()]

    frame_fixes = [x for x in (rs.get("frame_fixes") or []) if isinstance(x, dict)]
    has_dmg_fix = len(damage_fixes) > 0
    has_field_fix = len(field_fixes) > 0
    has_unauth_fix = len(unauth_anims) > 0

    # Filter out any accidental damage-preservation phrases when this repair explicitly adjusts damage!
    raw_prot = [str(x).strip() for x in (rs.get("protected_items") or []) if str(x).strip()]
    clean_prot: list[str] = []
    for item in raw_prot:
        if has_dmg_fix and any(k in item for k in ("伤害", "damage", "攻击力")):
            continue
        if item not in clean_prot:
            clean_prot.append(item)

    if frame_fixes:
        clean_prot = (["all other frame phases", "other hitbox fields", "unauthorized moves"] if is_en
                      else ["未列入修复的帧段", "其余判定属性", "未授权招式"])
    if not clean_prot:
        if is_en:
            clean_prot = ["all frame durations (startup/active/recovery)", "all other hitbox fields", "all unauthorized moves"]
        else:
            clean_prot = ["全部帧数（起手/有效/收招）", "其余判定属性", "其余未授权招式"]

    keep_parts: list[str] = []
    for kv in keep_values:
        k_lbl = str(kv.get("label") or "").strip()
        k_val = kv.get("value")
        if k_lbl and k_val is not None:
            keep_parts.append(f"{k_lbl}保留 {k_val}" if not is_en else f"keep {k_lbl} at {k_val}")
    for cp in clean_prot:
        if cp not in keep_parts:
            keep_parts.append(cp)
    keep_summary = ("、".join(keep_parts)) if not is_en else (", ".join(keep_parts))

    lines: list[str] = []
    if is_en:
        lines.append("Perform a directed acceptance repair on my existing YYH Character Studio project (fix ONLY the failed items below; keep the original round baseline unchanged and do NOT re-apply relative deltas).")
    else:
        lines.append("请在我当前已有的《幽游白书 · 魔强统一战》角色工坊工程上执行【验收失败定向修复】（只修正下方未通过项，保持本轮原始冻结起点不变，切勿重复叠加相对增量）。")

    lines.append("")
    lines.append("1. Directed Repair Scope & Frozen Baseline:" if is_en else "1. 本次定向修复范围与冻结起点：")
    if pid:
        rev_tag = f", base_revision={cur_rev}" if cur_rev else ""
        lines.append(
            f"- Target project (write with latest revision): \"{pid}\" ({pname}{rev_tag})"
            if is_en
            else f"- 目标工程（写回请使用当前最新 revision）：\"{pid}\"（{pname}{rev_tag}）"
        )
    if base_snap or intent_id or base_rev:
        b_bits: list[str] = []
        if intent_id:
            b_bits.append(f"intent_id={intent_id}")
        if base_snap:
            b_bits.append(f"baseline_snapshot_id={base_snap}")
        if base_rev:
            b_bits.append(f"baseline_revision={base_rev}")
        lines.append(
            f"- Frozen round baseline (acceptance compares against this): {', '.join(b_bits)}"
            if is_en
            else f"- 本轮冻结起点（复验继续以此起点核对，不重建起点）：{', '.join(b_bits)}"
        )
    lines.append(f"- Target move: {target_label}" if is_en else f"- 目标动作：{target_label}")
    if orig_goal:
        lines.append(
            f"- Original round goal (read-only context): {orig_goal}"
            if is_en
            else f"- 原始本轮目标参考：{orig_goal}"
        )

    lines.append("")
    lines.append("2. Exact Required Fixes (Do ONLY these):" if is_en else "2. 本次必须修正的单项（只做以下改动）：")
    for df in damage_fixes:
        d_aid = str(df.get("anim_id") if df.get("anim_id") is not None else aid_str)
        b_val = df.get("baseline")
        t_val = df.get("target")
        c_val = df.get("current")
        ri = str(df.get("repair_instruction") or "").strip()
        if df.get("mode") == "runtime_hp_drop":
            config = df.get("config_current")
            lines.append(
                f"- #{d_aid} HP loss on hit {c_val} → {t_val} (baseline {b_val}). Editor damage is {config}. Tune it and verify under identical hit conditions."
                if is_en else
                f"- #{d_aid} 实机扣血当前 {c_val}，目标 {t_val}，本轮实测起点 {b_val}。当前配置伤害 {config}。请试调配置并同条件复验，以实际扣血为准。"
            )
            continue
        if not ri and b_val is not None and t_val is not None and c_val is not None:
            gap = int(t_val) - int(c_val)
            ri = f"起点 {b_val}，目标 {t_val}，当前 {c_val}，需{'补' if gap > 0 else '减'} {abs(gap)}"
        if is_en:
            lines.append(f"- Set #{d_aid} config damage (`attack_hdr.damage`) directly from {c_val} to {t_val} ({ri}). Original round baseline is {b_val} — do NOT stack another relative delta.")
        else:
            lines.append(f"- 只把 #{d_aid} 的配置伤害（`attack_hdr.damage`）从当前 {c_val} 调到 {t_val}（{ri}）。本轮起点 {b_val}，切勿再叠加相对增量。")

    for fix in frame_fixes:
        key = str(fix["aspect"])
        label = ASPECT_LABELS.get(key, {}).get("en" if is_en else "zh", key)
        lines.append(f"- #{aid_str} {label} {fix['current']}f → {fix['target']}f (dur).")
    for ff in field_fixes:
        f_aid = str(ff.get("anim_id") if ff.get("anim_id") is not None else aid_str)
        f_lbl = str(ff.get("label") or ff.get("field") or "未授权字段").strip()
        f_field = str(ff.get("field") or "").strip()
        f_tag = f"{f_lbl} ({f_field})" if (f_field and f_field not in f_lbl) else f_lbl
        f_before = ff.get("before")
        f_after = ff.get("after")
        if f_before is not None and f_after is not None:
            if is_en:
                lines.append(f"- Revert ONLY #{f_aid} {f_tag} from {f_after} back to {f_before}.")
            else:
                lines.append(f"- 仅撤销 #{f_aid} 的{f_tag}变动，将 {f_after} 改回 {f_before}。")
        else:
            mfix = str(ff.get("minimal_fix") or ff.get("message") or "").strip()
            lines.append(f"- {mfix or f'撤销 #{f_aid} 的 {f_tag} 未授权变动'}")

    for ua in unauth_anims:
        u_aid = ua.get("anim_id")
        u_nm = str(ua.get("name") or "").strip()
        u_rs = str(ua.get("reason") or "").strip()
        if is_en:
            lines.append(f"- Restore unauthorized edited move #{u_aid} {u_nm} ({u_rs}); if caused by a shared hitbox slot, isolate the slot via `POST /api/v1/projects/{pid or '<pid>'}/hitboxes/{{hb_id}}/isolate` or pass `target_anim_id={aid_str or '<aid>'}` so other moves remain untouched.")
        else:
            lines.append(f"- 撤销越界改动的招式 #{u_aid}{(' ' + u_nm) if u_nm else ''}（{u_rs or '相对本轮起点被连带修改'}）；若因共享判定槽导致，请先调用 `POST /api/v1/projects/{pid or '<pid>'}/hitboxes/{{hb_id}}/isolate` 或在写回时传 `target_anim_id={aid_str or '<aid>'}` 自动独立拆分。")

    for note in other_notes:
        lines.append(f"- {note}")

    if not (frame_fixes or damage_fixes or field_fixes or unauth_anims or other_notes):
        lines.append("- Fix the reported acceptance failure while keeping the original round baseline unchanged." if is_en else "- 仅修正上方验收报告中的失败项，保持本轮冻结起点与其他配置不动。")

    lines.append("")
    lines.append("3. MUST Keep Untouched:" if is_en else "3. 明确保留不动：")
    if is_en:
        lines.append(f"- {keep_summary}.")
    else:
        kv_strs = [f"{kv['label']}保留 {kv['value']}" for kv in keep_values if kv.get("label") and kv.get("value") is not None]
        other_str = "、".join(clean_prot)
        if kv_strs and other_str:
            lines.append(f"- {'，'.join(kv_strs)}；{other_str}保持不动。")
        elif kv_strs:
            lines.append(f"- {'，'.join(kv_strs)}。")
        else:
            lines.append(f"- {other_str}保持不动。")
    if unver_notes:
        for un in unver_notes:
            lines.append(f"- Note: {un}" if is_en else f"- 说明：{un}")
    elif has_field_fix and any("chip_stun" in str(ff.get("field") or "") for ff in field_fixes):
        lines.append(
            "- Note: This acceptance verifies config fields (`attack_hdr.chip_stun`); runtime stun/chip behavior still requires separate verification."
            if is_en
            else "- 说明：本次验收仅核对配置字段（`attack_hdr.chip_stun`），实机眩晕/削血效果仍需额外验证。"
        )

    lines.append("")
    if agent_mode == "web_chat":
        lines.append("4. How to Apply in Studio UI:" if is_en else "4. 工坊界面修复步骤：")
        lines.append(
            f"- Open project \"{pid or '<pid>'}\", edit ONLY the exact field(s) listed in Section 2 on {target_label} (keep [Single Move Only / Auto-Isolate Shared Slot] active), save, and re-run Acceptance."
            if is_en
            else f"- 在当前工程「{pid or '<pid>'}」中定位到 {target_label}，仅按第 2 节修正对应数值（保持「🔒 仅改本招（自动独立拆分）」开启），保存后点击「运行验收」复核。"
        )
    else:
        lines.append("4. Local Studio API Execution & Verification:" if is_en else "4. 本地工坊写回与复验步骤：")
        if studio_url:
            lines.append(f"- Studio API: {studio_url}" if is_en else f"- 本地工坊地址：{studio_url}")
        if has_dmg_fix or has_field_fix or has_unauth_fix:
            lines.append(
                f"- Apply the exact fix via `PUT /api/v1/projects/{pid or '<pid>'}/hitboxes/{{hb_slot}}` with `target_anim_id={aid_str or '<aid>'}` and latest `base_revision={cur_rev or '<latest_rev>'}`."
                if is_en
                else f"- 使用最新 `base_revision={cur_rev or '<latest_rev>'}` 调用 `PUT /api/v1/projects/{pid or '<pid>'}/hitboxes/{{hb_slot}}`（传入 `target_anim_id={aid_str or '<aid>'}` 防止连带其他招式），仅落盘第 2 节指定的字段修正。"
            )
        if frame_fixes:
            endpoint = f"PUT /api/v1/projects/{pid}/animations/{aid_str}"
            lines.append(
                f"- Read the latest revision after each write. Use `{endpoint}` with keyframes and base_revision to update the specified durations."
                if is_en else
                f"- 每次写回后重新读取最新工程版本。使用 `{endpoint}` 提交 keyframes 和最新 base_revision，仅调整上面指定的时长。"
            )
        lines.append(
            f"- Re-run `POST /api/v1/projects/{pid or '<pid>'}/auto-acceptance` (automatically verified against frozen baseline {base_snap or base_rev or 'round_start'}) and report the exact before/after values."
            if is_en
            else f"- 写回后直接调用 `POST /api/v1/projects/{pid or '<pid>'}/auto-acceptance`（服务端将自动沿用本轮冻结起点 {base_snap or base_rev or 'round_start'} 复验），并汇报修改前后数值。"
        )

    task_obj: dict[str, Any] = {
        "schema": SCHEMA_VERSION,
        "studio": studio,
        "route": "continue",
        "project_mode": "existing" if pid else "new",
        "writable": bool(pid),
        "is_repair": True,
        "blocked_reason": "",
        "lang": lang,
        "agent_mode": agent_mode,
        "project": {
            "id": pid,
            "name": pname,
            "project_kind": str(project.get("project_kind") or ""),
            "vanilla_slot": project.get("vanilla_slot"),
            "revision": cur_rev,
            "is_example": bool(project.get("is_example")),
        },
        "selection": {
            **{k: v for k, v in selection.items() if v not in (None, "")},
            **({"anim_id": aid_str} if aid_str else {}),
            **({"anim_name": anim_name} if anim_name else {}),
        },
        "repair_spec": rs,
        "goal": str(payload.get("goal") or "").strip(),
        "preserve": keep_parts,
        "capabilities": capabilities,
    }
    if agent_mode != "web_chat" and studio_url:
        task_obj["studio_url"] = studio_url

    return {
        "ok": True,
        "schema": SCHEMA_VERSION,
        "task": task_obj,
        "prompt": "\n".join(lines).strip() + "\n",
    }


def build_studio_task(payload: dict[str, Any]) -> dict[str, Any]:
    """Build a structured `yyh-studio-task/1` task object and rendered prompt text."""
    studio = str(payload.get("studio") or "character").strip().lower()
    if studio not in VALID_STUDIOS:
        studio = "character"
    lang = "en" if str(payload.get("lang") or "zh").strip().lower().startswith("en") else "zh"
    is_en = lang == "en"
    agent_mode = normalize_agent_mode(payload.get("agent_mode") or payload.get("ai_env"))

    raw_project = payload.get("project") if isinstance(payload.get("project"), dict) else {}
    raw_selection = payload.get("selection") if isinstance(payload.get("selection"), dict) else {}
    raw_prev_round = payload.get("previous_round") if isinstance(payload.get("previous_round"), dict) else {}
    capabilities = payload.get("capabilities") if isinstance(payload.get("capabilities"), dict) else {}
    source_reference = payload.get("source_reference") if isinstance(payload.get("source_reference"), dict) else {}

    raw_project_kind = str(raw_project.get("project_kind") or "")
    route = normalize_route(payload.get("route") or payload.get("preset"), studio=studio, project_kind=raw_project_kind)

    # Route-to-studio canonical ownership (prevents stage/hd tasks from leaking character studio URLs/projects!)
    if route == "stage":
        studio = "stage"
    elif route == "hd_skin":
        studio = "hd"

    project_mode = str(payload.get("project_mode") or "").strip().lower()
    # Strict Cross-Work Isolation (C01-C03):
    # - Starting a NEW original fighter / HD skin / stage NEVER inherits a character vanilla_mod project, #130, or heavy-punch feedback!
    is_new_work_mode = project_mode == "new"
    if not project_mode:
        if route == "original" and raw_project_kind == "vanilla_mod":
            is_new_work_mode = True
        elif route in ("hd_skin", "stage") and raw_project_kind in ("vanilla_mod", "original"):
            is_new_work_mode = True

    if is_new_work_mode:
        project: dict[str, Any] = {}
        if route in ("vanilla_tuning", "vanilla_skill_mod", "skill_forge"):
            selection: dict[str, Any] = {
                k: v for k, v in raw_selection.items()
                if k in ("anim_id", "anim_name", "fighter_slot", "aspect", "explicit_locked")
            }
        else:
            selection = {
                k: v for k, v in raw_selection.items()
                if k in ("fighter_key", "pose_id", "tab") and route != "original" and route != "stage"
            }
            if route == "stage" and raw_selection.get("tab") in STAGE_TAB_LABELS:
                selection["tab"] = raw_selection["tab"]
        previous_round: dict[str, Any] = {}
    else:
        project = dict(raw_project)
        selection = dict(raw_selection)
        previous_round = dict(raw_prev_round)

    project_kind = str(project.get("project_kind") or "")
    goal = str(payload.get("goal") or payload.get("idea") or "").strip()
    preserve = _normalize_list(payload.get("preserve"))
    # NEVER auto-fill mechanics when caller passed [] or omitted!
    mechanics = _normalize_list(payload.get("mechanics") if "mechanics" in payload else payload.get("genes"))
    physique = str(payload.get("physique") or "").strip().lower()
    voice_plan = str(payload.get("voice_plan") or "").strip().lower()

    studio_url = str(payload.get("studio_url") or "").strip()
    hd_studio_url = str(payload.get("hd_studio_url") or "").strip()
    stage_studio_url = str(payload.get("stage_studio_url") or "").strip()
    if route == "hd_skin" and hd_studio_url:
        studio_url = hd_studio_url
    elif route == "stage" and stage_studio_url:
        studio_url = stage_studio_url

    # P1-1 (R6-11 / R6-12): Structured directed repair tasks bypass the generic natural-language wish parser completely!
    if isinstance(payload.get("repair_spec"), dict) and payload.get("repair_spec"):
        return _build_structured_repair_task(
            payload,
            studio=studio,
            lang=lang,
            agent_mode=agent_mode,
            project=project,
            selection=selection,
            studio_url=studio_url,
            capabilities=capabilities,
        )

    pid = str(project.get("id") or "").strip()
    pname = str(project.get("name") or pid or "").strip()
    revision = str(project.get("revision") or "").strip()
    is_example = bool(project.get("is_example"))

    anim_id = str(selection.get("anim_id") or "").strip()
    anim_name = str(selection.get("anim_name") or "").strip()
    tab_key = str(selection.get("tab") or "").strip()
    frame_name = str(selection.get("frame") or "").strip()
    skill_slot = str(selection.get("skill_slot") or "").strip()
    fighter_key = str(selection.get("fighter_key") or "").strip()
    pose_id = str(selection.get("pose_id") or "").strip()

    # Fighter & Move Intent Resolution for vanilla_tuning / continue on character studio (E01-E04, A1-A2)
    target_resolution: dict[str, Any] | None = None
    target_fighter: dict[str, Any] | None = None
    edit_spec: dict[str, Any] | None = None
    conflict_blocked = False
    conflict_kind = ""
    target_aspect = str(payload.get("target_aspect") or selection.get("aspect") or "").strip().lower()
    explicit_anim_locked = bool(payload.get("target_locked") or selection.get("explicit_locked"))
    target_confirmed = bool(payload.get("target_confirmed"))
    if studio == "character" and route in ("vanilla_tuning", "continue", "section"):
        proj_f_slot = project.get("vanilla_slot") if (pid and project_kind == "vanilla_mod") else None
        cur_f_slot = selection.get("fighter_slot")
        if cur_f_slot is None:
            cur_f_slot = proj_f_slot
        cur_move_vals = payload.get("current_move_values") if isinstance(payload.get("current_move_values"), dict) else None
        if cur_move_vals is None and isinstance(project.get("baseline_summary"), dict):
            cur_move_vals = project["baseline_summary"]
        start_mm_ok = bool(payload.get("start_value_mismatch_confirmed"))
        target_resolution = resolve_move_intent(
            goal,
            preserve,
            current_fighter_slot=int(cur_f_slot) if cur_f_slot is not None and str(cur_f_slot).isdigit() else None,
            project_fighter_slot=int(proj_f_slot) if proj_f_slot is not None and str(proj_f_slot).isdigit() else None,
            project_id=pid,
            project_name=pname,
            current_anim_id=anim_id if (anim_id and (pid or explicit_anim_locked)) else None,
            explicit_anim_locked=explicit_anim_locked,
            explicit_aspect=target_aspect,
            current_move_values=cur_move_vals,
            start_value_mismatch_confirmed=start_mm_ok,
            damage_target_mode=str(payload.get("damage_target_mode") or ""),
        )
        target_fighter = target_resolution.get("fighter")
        edit_spec = target_resolution.get("edit_spec") or parse_modification_spec(goal, preserve, explicit_aspect=target_aspect)
        if edit_spec.get("primary_aspect"):
            target_aspect = edit_spec["primary_aspect"]

        r_status = target_resolution["status"]
        conflict_kind = str(target_resolution.get("conflict_kind") or "")
        r_move = target_resolution.get("resolved_move")
        forbidden_ids = set(target_resolution.get("forbidden_anim_ids") or [])

        if r_status == "resolved" and r_move:
            anim_id = str(r_move["anim_id"])
            anim_name = f"{r_move['name_zh']} ({r_move['input']})" if not is_en else f"{r_move['name_en']} ({r_move['input']})"
        elif r_status == "conflict":
            if conflict_kind in (
                "fighter_project_mismatch",
                "same_move_contradiction",
                "aspect_contradiction",
                "move_forbidden",
                "start_value_mismatch",
                "numeric_clarification_required",
            ):
                # A1/A2/R5 HARD GUARD: NEVER attach a writable target or stale project ID on conflict/mismatch!
                conflict_blocked = True
                req_m = target_resolution.get("requested_move")
                if conflict_kind in ("fighter_project_mismatch", "start_value_mismatch", "numeric_clarification_required") and req_m:
                    anim_id = str(req_m["anim_id"])
                    anim_name = f"{req_m['name_zh']} ({req_m['input']})" if not is_en else f"{req_m['name_en']} ({req_m['input']})"
                else:
                    anim_id = ""
                    anim_name = ""
            elif r_move:
                # move_selection_mismatch (E03 / A3 / R6-04): ONLY writable once player explicitly confirms target switch!
                anim_id = str(r_move["anim_id"])
                anim_name = f"{r_move['name_zh']} ({r_move['input']})" if not is_en else f"{r_move['name_en']} ({r_move['input']})"
                if target_confirmed:
                    target_resolution["status"] = "resolved"
                    target_resolution["writable"] = True
                else:
                    conflict_blocked = True
                    target_resolution["writable"] = False
            else:
                conflict_blocked = True
                anim_id = ""
                anim_name = ""
        elif r_status == "unsupported":
            conflict_blocked = True
            req_m = target_resolution.get("requested_move")
            if req_m:
                anim_id = str(req_m["anim_id"])
                anim_name = f"{req_m['name_zh']} ({req_m['input']})" if not is_en else f"{req_m['name_en']} ({req_m['input']})"
        elif r_status in ("ambiguous", "unselected"):
            # Do NOT leak stale #128 / idle_1 before the user resolves an ambiguous or unselected target!
            if not pid or r_status == "ambiguous":
                anim_id = ""
                anim_name = ""
                if not pid:
                    frame_name = ""
                    skill_slot = ""

        # Filter out previous_round feedback if it belonged to a DIFFERENT move, forbidden move, DIFFERENT aspect, or superseded revision (E03 / L03 / A2 / A5)!
        if previous_round:
            if conflict_blocked:
                previous_round = {}
            else:
                fb_aid = previous_round.get("anim_id")
                fb_rev = str(previous_round.get("revision") or "").strip()
                fb_aspect = str(previous_round.get("target_aspect") or "").strip().lower()
                cur_aspects = set((edit_spec or {}).get("target_aspects") or [])
                cur_protected = set((edit_spec or {}).get("protected_aspects") or [])
                if fb_aid is not None and str(fb_aid).isdigit():
                    fb_aid_int = int(fb_aid)
                    if (anim_id and str(fb_aid_int) != str(anim_id)) or (fb_aid_int in forbidden_ids):
                        previous_round = {}
                elif forbidden_ids:
                    fb_blob = f"{previous_round.get('approved_items') or ''} {previous_round.get('rejected_moment') or ''} {previous_round.get('allowed_scope') or ''}"
                    if any(f"#{fid}" in fb_blob for fid in forbidden_ids):
                        previous_round = {}
                # A5: Drop stale feedback from an older/restored revision unless explicitly bound to current round
                if previous_round and revision and fb_rev and fb_rev != revision and not previous_round.get("carry_across_revision"):
                    previous_round = {}
                # A2 / A5: Drop old recovery feedback if user is now targeting a different aspect (e.g. startup/damage) and NOT referencing that feedback
                if previous_round and cur_aspects and not previous_round.get("for_current_goal"):
                    if not fb_aspect:
                        fb_txt_all = f"{previous_round.get('allowed_scope') or ''} {previous_round.get('rejected_moment') or ''}"
                        if "收招" in fb_txt_all and "起手" not in fb_txt_all and "伤害" not in fb_txt_all:
                            fb_aspect = "recovery"
                    if fb_aspect and fb_aspect not in cur_aspects:
                        if fb_aspect in cur_protected or (cur_aspects - {fb_aspect}):
                            previous_round = {}

                # B05: Guard against contradictory approved_items vs current round's target_aspects!
                if previous_round and previous_round.get("approved_items") and cur_aspects:
                    raw_apps = _normalize_list(previous_round.get("approved_items"))
                    override_ok = bool(payload.get("approved_override_confirmed") or previous_round.get("approved_override_confirmed"))
                    kept_apps: list[str] = []
                    conflicting_apps: list[str] = []
                    for it in raw_apps:
                        it_asps = set(_detect_aspects_in_clause(it.lower()))
                        # Does this approved item lock the SAME move (or unspecified move) and an aspect now targeted?
                        same_or_any_move = (not anim_id) or (f"#{anim_id}" in it) or ("#" not in it)
                        if same_or_any_move and (it_asps & cur_aspects):
                            conflicting_apps.append(it)
                        else:
                            kept_apps.append(it)
                    if conflicting_apps:
                        if override_ok:
                            previous_round = {**previous_round, "approved_items": kept_apps}
                        else:
                            conflict_blocked = True
                            conflict_kind = "approved_item_conflict"
                            conflict_q = (
                                f"本轮目标要求重新调整「{'、'.join(ASPECT_LABELS.get(a, {}).get('zh', a) for a in sorted(cur_aspects))}」，"
                                f"但旧版本曾记录已认可项「{'、'.join(conflicting_apps)}」。"
                                "请先确认是否允许解除该旧认可后再生成写入任务（绝不把两条相反指令一起发给 Agent）。"
                            )
                            if isinstance(target_resolution, dict):
                                target_resolution["status"] = "conflict"
                                target_resolution["conflict_kind"] = "approved_item_conflict"
                                target_resolution["writable"] = False
                                target_resolution["question"] = conflict_q
                                target_resolution["conflicting_approved_items"] = conflicting_apps
                            previous_round = {}

    # Clean stale character selection fields when no project exists or conflict blocks write
    if studio == "character" and (not pid or conflict_blocked) and not is_new_work_mode:
        frame_name = ""
        skill_slot = ""

    art_relay_needed = (agent_mode == "local_no_image") and _needs_art_relay(
        route, goal, selection, payload.get("art_needed", "auto")
    )

    is_writable_task = (not conflict_blocked) and (
        target_resolution is None
        or target_resolution.get("status") not in ("conflict", "unsupported", "ambiguous", "unselected")
    )
    if conflict_blocked:
        is_writable_task = False

    # Structured task object (yyh-studio-task/1)
    effective_project = (
        {
            "id": pid,
            "name": pname,
            "project_kind": project_kind,
            "vanilla_slot": project.get("vanilla_slot"),
            "revision": revision,
            "is_example": is_example,
        }
        if not conflict_blocked
        else {
            "id": "",
            "name": "",
            "project_kind": "",
            "revision": "",
            "is_example": False,
            "blocked_open_project_id": pid,
            "blocked_open_project_name": pname,
        }
    )
    task_obj: dict[str, Any] = {
        "schema": SCHEMA_VERSION,
        "studio": studio,
        "route": route,
        "project_mode": "blocked" if conflict_blocked else ("new" if is_new_work_mode or not pid else "existing"),
        "writable": is_writable_task,
        "blocked_reason": conflict_kind if conflict_blocked else "",
        "lang": lang,
        "agent_mode": agent_mode,
        "project": effective_project,
        "source_reference": source_reference if source_reference else None,
        "selection": {k: v for k, v in selection.items() if v not in (None, "")},
        "target_resolution": target_resolution,
        "edit_spec": edit_spec,
        "goal": goal,
        "preserve": preserve,
        "mechanics": mechanics,
        "art_relay_included": art_relay_needed,
        "previous_round": previous_round if previous_round else None,
        "capabilities": capabilities,
    }
    if anim_id:
        task_obj["selection"]["anim_id"] = anim_id
    else:
        task_obj["selection"].pop("anim_id", None)
    if anim_name:
        task_obj["selection"]["anim_name"] = anim_name
    else:
        task_obj["selection"].pop("anim_name", None)
    if not frame_name:
        task_obj["selection"].pop("frame", None)
    if not skill_slot:
        task_obj["selection"].pop("skill_slot", None)
    if target_fighter:
        task_obj["selection"]["fighter_slot"] = target_fighter["slot"]
        task_obj["selection"]["fighter_name"] = target_fighter["name_en"] if is_en else target_fighter["name_zh"]
    if target_aspect:
        task_obj["selection"]["aspect"] = target_aspect
    else:
        task_obj["selection"].pop("aspect", None)
    if agent_mode != "web_chat" and studio_url:
        task_obj["studio_url"] = studio_url

    # Render prompt text strictly obeying priority & mode rules
    lines: list[str] = []

    def _selection_summary() -> str:
        bits: list[str] = []
        if target_fighter:
            bits.append(target_fighter["name_en"] if is_en else target_fighter["name_zh"])
        if anim_id:
            bits.append(f"#{anim_id}" + (f" ({anim_name})" if anim_name else ""))
        if edit_spec and (edit_spec.get("actions") or []):
            acts_txt = " + ".join(_format_action_brief(a, en=is_en) for a in edit_spec["actions"])
            if (edit_spec.get("constraints") or {}).get("total_frames_unchanged"):
                acts_txt += (" (keep total frames unchanged)" if is_en else "（约束：总帧数不变）")
            bits.append(f"aspects={acts_txt}" if is_en else f"聚焦环节={acts_txt}")
        elif target_aspect:
            asp_lbl = (ASPECT_LABELS.get(target_aspect) or {}).get(lang, target_aspect)
            bits.append(f"aspect={asp_lbl}" if is_en else f"聚焦环节={asp_lbl}")
        if frame_name:
            bits.append(f"frame={frame_name}" if is_en else f"精灵帧={frame_name}")
        if skill_slot:
            bits.append(f"skill={skill_slot}" if is_en else f"技能槽={skill_slot}")
        if fighter_key:
            bits.append(f"fighter={fighter_key}" if is_en else f"目标角色={fighter_key}")
        if pose_id:
            bits.append(f"pose={pose_id}" if is_en else f"姿态={pose_id}")
        if tab_key and (pid or studio != "character") and not conflict_blocked:
            lbl_map = CHAR_TAB_LABELS if studio == "character" else (STAGE_TAB_LABELS if studio == "stage" else HD_TAB_LABELS)
            t_lbl = (lbl_map.get(tab_key) or {}).get(lang, tab_key)
            bits.append(f"tab=[{t_lbl}]" if is_en else f"当前板块【{t_lbl}】")
        return " · ".join(bits)

    sel_str = _selection_summary()

    # 1. Header & Explicit Goal (Priority #1)
    if route == "vanilla_tuning":
        lines.append(
            "You are co-creating a focused vanilla fighter move adjustment in Yu Yu Hakusho: Makyou Toitsusen — Character Studio."
            if is_en
            else "请你作为我的《幽游白书 · 魔强统一战》角色工坊共创伙伴，协助完成一次聚焦的【原版角色招式微调】（0 画图）。"
        )
    elif route == "vanilla_skill_mod":
        lines.append(
            "You are co-creating a Vanilla Fighter Skill Mod in Yu Yu Hakusho: Makyou Toitsusen — Character Studio (0 sprite drawing required)."
            if is_en
            else "请你作为我的《幽游白书 · 魔强统一战》角色工坊共创伙伴，协助制作【原版角色技能魔改】（0 画图）。"
        )
    elif route == "original":
        lines.append(
            "You are co-creating an original fighter for Yu Yu Hakusho: Makyou Toitsusen — Character Studio."
            if is_en
            else "请你作为我的《幽游白书 · 魔强统一战》角色工坊共创伙伴，和我多轮打磨一名【原创格斗角色】。"
        )
    elif route == "hd_skin":
        lines.append(
            "You are co-creating an L4 HD Skin / Outfit Reskin in Yu Yu Hakusho: Makyou Toitsusen — HD Pack Studio (100% vanilla moves & feel preserved)."
            if is_en
            else "请你作为我的《幽游白书 · 魔强统一战》高清工坊共创伙伴，协助制作一套【原版高清换皮 / 换装皮肤】（完全保留原版招式与手感）。"
        )
    elif route == "stage":
        lines.append(
            "You are co-creating a custom battle stage in Yu Yu Hakusho: Makyou Toitsusen — Stage Studio."
            if is_en
            else "请你作为我的《幽游白书 · 魔强统一战》地图工坊共创伙伴，协助打磨一张【自定义战斗舞台】。"
        )
    elif route in ("continue", "section"):
        lines.append(
            "Continue iterating on my existing YYH Mod Studio project based on the active selection and latest feedback."
            if is_en
            else "请在我当前已有的《幽游白书 · 魔强统一战》工坊工程上继续定向精修（直接在现有工程上续改，不要另起炉灶重开新档）。"
        )
    elif route == "skill_forge":
        lines.append(
            "You are co-creating a custom 68000 skill mechanic in YYH Character Studio (Skill-Forge)."
            if is_en
            else "请你作为我的《幽游白书 · 魔强统一战》Skill-Forge 机制共创伙伴，协助设计与验证自定义技能机制。"
        )

    lines.append("")
    lines.append("1. Player Goal & Boundaries (Highest Priority):" if is_en else "1. 本轮目标与边界（最高优先级）：")
    if goal:
        lines.append(f"- Goal: {goal}" if is_en else f"- 本轮想改：{goal}")
    else:
        lines.append(
            "- Goal: (Not filled yet — propose 2 focused options first and confirm with me before editing.)"
            if is_en
            else "- 本轮想改：（尚未填写——请先给我 2 个有明显取舍的方案，等我选定后再动手。）"
        )

    if conflict_blocked:
        tr_q = (target_resolution or {}).get("question") or ""
        if conflict_kind == "fighter_project_mismatch":
            pf = (target_resolution or {}).get("project_fighter")
            pf_nm = (pf["name_en"] if is_en else pf["name_zh"]) if pf else (pname or pid)
            tf_nm = (target_fighter["name_en"] if is_en else target_fighter["name_zh"]) if target_fighter else ("target fighter" if is_en else "目标角色")
            lines.append(
                f"- Target project: [BLOCKED — READ-ONLY CLARIFICATION ONLY] Current open project belongs to {pf_nm} (do NOT write to it); ask me to switch to or create a {tf_nm} draft first."
                if is_en
                else f"- 目标工程：【冲突已拦阻·仅限澄清，禁止写回】当前已打开的是「{pf_nm}」工程（绝不写入或覆盖它）；请先让我切换到或新建「{tf_nm}」微调草稿。"
            )
        elif conflict_kind == "unsupported_in_route":
            lines.append(
                f"- Target project: [ROUTE CLARIFICATION] {tr_q}"
                if is_en
                else f"- 目标边界提示：【当前路线不支持】{tr_q}"
            )
        else:
            lines.append(
                f"- Target project: [BLOCKED — UNRESOLVED CONTRADICTION] {tr_q or 'Goal and Preserve contradict each other. Ask for clarification before editing anything.'}"
                if is_en
                else f"- 目标工程：【冲突未解·禁止生成写入指令】{tr_q or '本轮想改与保留不动存在矛盾，请先向我澄清再动手。'}"
            )
    elif pid:
        rev_tag = f", base_revision={revision}" if revision else ""
        ex_tag = " [built-in example — clone or save as new before overwriting]" if (is_example and is_en) else (
            " 【内置示例工程——建议另存或新建个人工程，不直接把示例当个人进度】" if is_example else ""
        )
        lines.append(
            f"- Target project: \"{pid}\" ({pname}{rev_tag}){ex_tag}"
            if is_en
            else f"- 目标工程：\"{pid}\"（{pname}{rev_tag}）{ex_tag}"
        )
    elif route == "original":
        lines.append(
            "- Target project: New Original Fighter draft (not created yet — do NOT overwrite any existing vanilla mod)."
            if is_en
            else "- 目标工程：新建原创角色草稿（尚未创建——绝不覆盖已有其他工程）。"
        )
    elif route == "hd_skin":
        lines.append(
            "- Target HD Pack (write target): New or explicitly selected HD Pack in HD Pack Studio (do NOT write into a Character Studio project)."
            if is_en
            else "- 写入目标（高清包）：在高清工坊新建或明确选中的高清包工程（绝不写回角色工坊工程）。"
        )
    elif route == "stage":
        lines.append(
            "- Target Stage (write target): New custom stage in Stage Studio (do NOT inherit another open stage or character project)."
            if is_en
            else "- 写入目标（地图工程）：在地图工坊新建或明确指定的舞台工程（不沿用其他已打开地图或角色工程）。"
        )
    elif route == "vanilla_tuning":
        lines.append(
            "- Target project: (No personal draft created yet — start by creating a draft for the selected vanilla fighter.)"
            if is_en
            else "- 目标工程：（尚未建立个人草稿——请先按选定角色与招式建立原版微调草稿，不要假装已有工程。）"
        )
    elif route in ("continue", "section"):
        lines.append(
            "- Target project: (No project selected yet — ask me which existing project to open first.)"
            if is_en
            else "- 目标工程：（当前尚未选中具体工程——请先向我确认要修改哪个已有工程，切勿猜测工程 ID。）"
        )

    if source_reference and any(source_reference.get(k) for k in ("name", "fighter_key", "project_id", "slug")):
        ref_lbl = str(
            source_reference.get("label")
            or source_reference.get("name")
            or source_reference.get("fighter_key")
            or source_reference.get("project_id")
            or source_reference.get("slug")
            or ""
        ).strip()
        ref_fk = str(source_reference.get("fighter_key") or "").strip()
        fk_note = f" ({ref_fk})" if (ref_fk and ref_fk not in ref_lbl) else ""
        lines.append(
            f"- Read-only source reference: {ref_lbl}{fk_note} (reference ONLY — never modify this source fighter)"
            if is_en
            else f"- 只读参考来源：{ref_lbl}{fk_note}（仅作换装/造型参考，绝不修改原角色工程）"
        )

    if sel_str:
        lines.append(f"- Active selection: {sel_str}" if is_en else f"- 当前焦点：{sel_str}")

    if not conflict_blocked and edit_spec and (edit_spec.get("actions") or []):
        cmv = payload.get("current_move_values") if isinstance(payload.get("current_move_values"), dict) else (
            project.get("baseline_summary") if isinstance(project.get("baseline_summary"), dict) else None
        )
        num_parts: list[str] = []
        for act in edit_spec["actions"]:
            asp_k = str(act.get("aspect") or "")
            lbl_k = (ASPECT_LABELS.get(asp_k) or {}).get("en" if is_en else "zh", asp_k)
            u_k = "f" if asp_k in ("startup", "active", "recovery") else ("" if is_en else "点")
            cur_v = cmv.get(asp_k) if isinstance(cmv, dict) else None
            van_v = cmv.get(f"vanilla_{asp_k}") if isinstance(cmv, dict) else None
            t_v = act.get("target_value")
            sd_v = act.get("signed_delta")
            if asp_k == "damage" and edit_spec.get("damage_target_mode") == "runtime_hp_drop":
                start = act.get("expected_start_value")
                target = str(t_v) if t_v is not None else (f"{int(sd_v):+d}" if sd_v is not None else str(act.get("direction") or ""))
                if start is not None:
                    target = f"{start} → {target}"
                num_parts.append(
                    f"HP lost on hit {target}. Measure the round baseline and candidate at matching hit timing. Current editor damage {cur_v}. Tune and retest."
                    if is_en else
                    f"实机扣血目标 {target} 点。先同条件复测起点，再调参并复验命中。当前编辑器伤害 {cur_v}，不要把目标扣血直接填入配置。"
                )
                continue
            if cur_v is not None and t_v is None and sd_v is not None:
                t_v = int(cur_v) + int(sd_v)
            if cur_v is not None and t_v is not None:
                van_tag = (
                    (f" (vanilla {van_v}{u_k})" if is_en else f"（原版 {van_v}{u_k}）")
                    if (van_v is not None and int(van_v) != int(cur_v))
                    else ("" if van_v is None else (f" (vanilla {van_v}{u_k})" if is_en else f"（原版 {van_v}{u_k}）"))
                )
                d_eff = int(t_v) - int(cur_v)
                d_str = f"{d_eff:+d}{u_k}"
                num_parts.append(
                    f"{lbl_k}: {cur_v} -> {t_v} ({d_str}){van_tag}"
                    if is_en
                    else f"{lbl_k} 这次从 {cur_v} 改到 {t_v}（{d_str}）{van_tag}"
                )
            elif t_v is not None:
                st_v = act.get("expected_start_value")
                if st_v is not None:
                    num_parts.append(f"{lbl_k}: {st_v} -> {t_v}{u_k}" if is_en else f"{lbl_k} 从 {st_v} 改到 {t_v}{u_k}")
                else:
                    num_parts.append(f"{lbl_k}: target {t_v}{u_k}" if is_en else f"{lbl_k} 目标改到 {t_v}{u_k}")
        if num_parts:
            lines.append(
                f"- Exact round target: {'; '.join(num_parts)}"
                if is_en
                else f"- 本轮明确数值目标：{'；'.join(num_parts)}"
            )
            task_obj["resolved_numeric_summary"] = "；".join(num_parts)

    if preserve:
        lines.append(
            f"- MUST keep / preserve untouched: {', '.join(preserve)}"
            if is_en
            else f"- 明确保留不动：{'、'.join(preserve)}"
        )
    elif route == "vanilla_tuning":
        lines.append(
            "- MUST keep / preserve untouched: Keep all other vanilla moves, hitboxes, physics, and voices untouched."
            if is_en
            else "- 明确保留不动：除本轮目标招式外，其余全部原版招式、判定、物理与配音保持原样。"
        )

    # Previous round feedback block (for Round 2+ refinement!)
    if previous_round and any(
        previous_round.get(k) for k in (
            "approved_items", "rejected_moment", "feedback_text", "issue_summary", "comment",
            "allowed_scope", "target_recovery", "player_summary",
        )
    ):
        lines.append("")
        lines.append("2. Previous Round Feedback (Carry Forward):" if is_en else "2. 上一轮试玩反馈（本轮定向精修依据）：")
        psummary = str(previous_round.get("player_summary") or "").strip()
        if psummary:
            lines.append(f"- Clear numerical target: {psummary}" if is_en else f"- 本轮明确数值目标：{psummary}")
        b_rec = previous_round.get("baseline_recovery")
        p_rec = previous_round.get("previous_recovery")
        t_rec = previous_round.get("target_recovery")
        if b_rec is not None and p_rec is not None and t_rec is not None:
            basis = str(previous_round.get("relative_basis") or "vs_vanilla")
            basis_lbl = (
                ("relative to vanilla baseline" if basis == "vs_vanilla" else "relative to previous round")
                if is_en
                else ("相对原版基准" if basis == "vs_vanilla" else "相对上一轮")
            )
            lines.append(
                f"- Recovery frame reference ({basis_lbl}): Vanilla={b_rec}f, Previous={p_rec}f -> Target={t_rec}f"
                if is_en
                else f"- 收招帧数基准（{basis_lbl}）：原版 {b_rec} 帧，上版 {p_rec} 帧 → 本次目标 {t_rec} 帧"
            )
        app_items = _normalize_list(previous_round.get("approved_items"))
        if app_items:
            lines.append(
                f"- What I liked / approved last round: {', '.join(app_items)}"
                if is_en
                else f"- 上次认可的部分（保持住）：{'、'.join(app_items)}"
            )
        rej = str(
            previous_round.get("rejected_moment")
            or previous_round.get("issue_summary")
            or previous_round.get("feedback_text")
            or previous_round.get("comment")
            or ""
        ).strip()
        if rej:
            lines.append(
                f"- What felt wrong / needs adjustment: {rej}"
                if is_en
                else f"- 哪一刻不满意：{rej}"
            )
        raw_scope = previous_round.get("allowed_scope")
        if isinstance(raw_scope, (list, tuple)):
            scope_items = [str(x).strip() for x in raw_scope if str(x).strip()]
            scope = (", " if is_en else "、").join(scope_items)
        else:
            scope = str(raw_scope or "").strip()
        if scope:
            lines.append(
                f"- Allowed scope for this round: {scope}"
                if is_en
                else f"- 本轮允许改动范围：{scope}"
            )
        proof = str(previous_round.get("verification_hint") or previous_round.get("proof_target") or "").strip()
        if proof:
            lines.append(
                f"- How to prove improvement: {proof}"
                if is_en
                else f"- 怎样证明已改善：{proof}"
            )

    # Collaboration Mode Block (strictly separated!)
    lines.append("")
    if agent_mode == "web_chat":
        lines.append("Collaboration Mode: Pure Web Chat AI (No local API/file access):" if is_en else "协作模式：纯网页聊天 AI（无本机接口权限）：")
        lines.append(
            "- Give me clear, self-contained step-by-step instructions I can click directly in the Studio UI, tell me what to inspect, and tell me the minimal feedback to bring back."
            if is_en
            else "- 请直接给我一步步可在工坊界面里点选操作的清单、需要肉眼/试玩核对的要点，以及试完后只需带回给你的最少反馈信息。"
        )
        lines.append(
            "- Do NOT output local server URLs, Python SDK calls, shell commands, or unrequested features."
            if is_en
            else "- 不要输出本机地址、脚本代码或我没要求的功能清单。"
        )
    else:
        lines.append(
            "Collaboration Mode: Local Studio Agent:"
            if is_en
            else "协作模式：本地工坊 Agent："
        )
        if studio_url:
            if studio == "character":
                lines.append(
                    f"- Studio URL: {studio_url} (read `/api/v1/meta`, `/api/v1/agent-guide`; use `StudioClient(\"{studio_url}\")` if running Python locally)."
                    if is_en
                    else f"- 工坊地址：{studio_url}（先读 `/api/v1/meta` 与 `/api/v1/agent-guide`；本地 Python 可用 `StudioClient(\"{studio_url}\")`）。"
                )
            elif studio == "hd":
                lines.append(
                    f"- HD Pack Studio URL: {studio_url} (read `/api/v1/agent-guide` & `/api/v1/catalog`; Python SDK: `HDStudioClient(\"{studio_url}\")`)."
                    if is_en
                    else f"- 高清工坊地址：{studio_url}（先读 `/api/v1/agent-guide` 与 `/api/v1/catalog`；本地 Python 可用 `HDStudioClient(\"{studio_url}\")`）。"
                )
            elif studio == "stage":
                lines.append(
                    f"- Stage Studio URL: {studio_url} (read `/api/v1/agent-guide` & `/api/v1/catalog`; Python SDK: `StageStudioClient(\"{studio_url}\")`)."
                    if is_en
                    else f"- 地图工坊地址：{studio_url}（先读 `/api/v1/agent-guide` 与 `/api/v1/catalog`；本地 Python 可用 `StageStudioClient(\"{studio_url}\")`）。"
                )
        if route == "hd_skin" and studio == "character" and hd_studio_url:
            lines.append(
                f"- Target HD Pack Studio URL: {hd_studio_url}"
                if is_en
                else f"- 高清换皮请在高清工坊完成：{hd_studio_url}"
            )
        lines.append(
            "- Concurrency & safety: Always save a snapshot before major edits, pass `base_revision` (or use partial PATCH endpoints) so you never overwrite my UI edits, never modify original `.md` ROMs, and never claim runtime pass if emulator scenarios did not run."
            if is_en
            else "- 协作安全与诚实验收：大改前先建快照；写回时携带 `base_revision` 或用局部 PATCH 接口以免覆盖我在界面上的改动；绝不修改原版 `.md` ROM；若实机场景未运行，不得宣称验收通过。"
        )
        lines.append(
            "- Delivery separation: Keep export, install-for-playtest (`activate=False`), and set-active (`activate=True`) separate until I confirm I like this version."
            if is_en
            else "- 交付分层：在我试玩认可前，只做导出草稿或安装试玩（`activate=False`），不要擅自切换我当前启用的 Mod。"
        )

    # Route-specific focused workflow (NO bloat, NO unrequested defaults!)
    lines.append("")
    lines.append("This Round's Workflow & Verification Check:" if is_en else "本轮步骤与核对标准：")

    def _build_preserve_clause(es: dict[str, Any] | None, *, en: bool) -> str:
        t_asps = set((es or {}).get("target_aspects") or [])
        p_asps = set((es or {}).get("protected_aspects") or [])
        p_fields = list((es or {}).get("protected_fields") or [])
        strict_wl = bool((es or {}).get("strict_field_whitelist"))
        items: list[str] = []
        if en:
            if "damage" not in t_asps:
                items.append("damage")
            for pf in p_fields:
                items.append(PROTECTED_FIELD_LABELS.get(pf, pf))
            if "frames" in p_asps or ("damage" in t_asps and not (t_asps & {"startup", "active", "recovery"}) and (strict_wl or bool(p_asps))):
                items.append("all frame durations (startup/active/recovery)")
            else:
                if "recovery" in p_asps and "recovery" not in t_asps:
                    items.append("recovery frames")
                if "startup" in p_asps and "startup" not in t_asps:
                    items.append("startup frames")
                if "active" in p_asps and "active" not in t_asps:
                    items.append("active frames")
            if (es or {}).get("constraints", {}).get("total_frames_unchanged"):
                items.append("total duration / total frame count")
            if "hitbox" not in t_asps:
                items.append("hitboxes")
            if strict_wl:
                items.append("all other fields within the move (strict whitelist)")
            items.append("physics & all other vanilla moves")
            return ", ".join(items)
        if "frames" in p_asps or ("damage" in t_asps and not (t_asps & {"startup", "active", "recovery"}) and (strict_wl or bool(p_asps))):
            items.append("全部关键帧时长（起手/有效/收招帧数）")
        else:
            if "recovery" in p_asps and "recovery" not in t_asps:
                items.append("收招帧数")
            if "startup" in p_asps and "startup" not in t_asps:
                items.append("起手帧数")
            if "active" in p_asps and "active" not in t_asps:
                items.append("有效帧数")
        for pf in p_fields:
            items.append(PROTECTED_FIELD_LABELS.get(pf, pf))
        if (es or {}).get("constraints", {}).get("total_frames_unchanged"):
            items.append("总时长/总帧数")
        if "damage" not in t_asps:
            items.append("伤害")
        if "hitbox" not in t_asps:
            items.append("判定框")
        if strict_wl:
            items.append("本招其余所有属性字段（严格白名单）")
        items.append("物理参数与其他全部原版招式")
        return "、".join(items)

    def _emit_blocked_conflict_steps() -> None:
        tr_q = (target_resolution or {}).get("question") or ""
        if conflict_kind == "fighter_project_mismatch":
            tf_nm = (target_fighter["name_en"] if is_en else target_fighter["name_zh"]) if target_fighter else ("target fighter" if is_en else "目标角色")
            pf = (target_resolution or {}).get("project_fighter")
            pf_nm = (pf["name_en"] if is_en else pf["name_zh"]) if pf else (pname or pid)
            if is_en:
                lines.extend([
                    f"- Step 1 (STOP — Do NOT write to {pf_nm}'s project): {tr_q}",
                    f"- Ask me whether to switch to an existing {tf_nm} project or create a brand-new {tf_nm} tuning draft first. Provide read-only advice only until I confirm.",
                ])
            else:
                lines.extend([
                    f"- 第 1 步（先停手，禁止写入「{pf_nm}」工程）：{tr_q}",
                    f"- 请先让我确认是新建「{tf_nm}」微调草稿还是切换到「{tf_nm}」已有工程；确认前只提供只读建议，绝不调用写回接口、绝不给当前工程留新快照。",
                ])
        elif conflict_kind == "unsupported_in_route":
            sugg = (edit_spec or {}).get("suggested_route") or ""
            sugg_lbl = {"hd_skin": "换外观（高清工坊）", "vanilla_skill_mod": "改原版技能 / Skill-Forge"}.get(sugg, "更合适的创作路线")
            if is_en:
                lines.extend([
                    f"- Step 1 (Route Mismatch — Do NOT silently rewrite into frame tuning): {tr_q}",
                    f"- Explain why pure vanilla frame tuning does not cover this request and guide me to switch to `{sugg or 'an appropriate route'}` before editing.",
                ])
            else:
                lines.extend([
                    f"- 第 1 步（当前路线不匹配，不强行改成帧数微调）：{tr_q}",
                    f"- 请先向我说明为什么这不属于纯帧数微调，并引导我切换到【{sugg_lbl}】后再动手。",
                ])
        else:
            cands = (target_resolution or {}).get("candidates") or []
            cand_txt = " / ".join(f"{c['name_zh']} ({c['input']})" for c in cands[:4])
            if is_en:
                lines.extend([
                    f"- Step 1 (Clarify Contradiction First — Do NOT emit write commands): {tr_q}",
                    "- Confirm which move and which property may actually be edited before running any write API or snapshot.",
                ])
            else:
                lines.extend([
                    f"- 第 1 步（先澄清矛盾，禁止发出写入指令）：{tr_q}",
                    f"- 请先向我确认本轮真正要改的动作与属性{('（可选替代招式：' + cand_txt + '）') if cand_txt else ''}，未确认前暂不写回任何工程。",
                ])

    if route == "vanilla_tuning":
        tr_status = (target_resolution or {}).get("status", "resolved" if anim_id else "unselected")
        target_label = f"#{anim_id}" + (f" ({anim_name})" if anim_name else "") if anim_id else ("target move" if is_en else "目标招式")
        fighter_label = (
            (target_fighter["name_en"] if is_en else target_fighter["name_zh"])
            if target_fighter
            else ("selected vanilla fighter" if is_en else "目标原版角色")
        )
        t_asps = list((edit_spec or {}).get("target_aspects") or [])
        actions_list = list((edit_spec or {}).get("actions") or [])
        constraints = dict((edit_spec or {}).get("constraints") or {})
        total_inv = bool(constraints.get("total_frames_unchanged"))
        primary_asp = t_asps[0] if t_asps else ""
        is_multi_asp = len(t_asps) >= 2
        keep_str = _build_preserve_clause(edit_spec, en=is_en)

        def _render_multi_substeps(en: bool, local_mode: bool) -> list[str]:
            subs: list[str] = []
            for idx_a, act in enumerate(actions_list):
                tag = f"3{chr(97 + idx_a)}"
                a_name = act["aspect"]
                brief = _format_action_brief(act, en=en)
                if a_name == "startup":
                    subs.append(
                        f"  - {tag}) {brief}: adjust ONLY startup keyframe `dur` BEFORE the red active attack frame(s)."
                        if en else
                        f"  - {tag}) {brief}：在【关键帧脚本】中调整红色攻击有效帧**之前**的起手/前摇关键帧时长（`dur`）。"
                    )
                elif a_name == "recovery":
                    subs.append(
                        f"  - {tag}) {brief}: adjust ONLY recovery keyframe `dur` AFTER the red active attack frame(s)."
                        if en else
                        f"  - {tag}) {brief}：在【关键帧脚本】中调整红色攻击有效帧**之后**的收招/后摇关键帧时长（`dur`）。"
                    )
                elif a_name == "active":
                    subs.append(
                        f"  - {tag}) {brief}: adjust ONLY the red active attack keyframe `dur`."
                        if en else
                        f"  - {tag}) {brief}：在【关键帧脚本】中调整红色攻击有效帧的持续时长（`dur`）。"
                    )
                elif a_name == "damage":
                    if local_mode:
                        subs.append(
                            f"  - {tag}) {brief}: check shared hitbox references first (`GET /api/v1/projects/{pid or '<pid>'}/hitboxes/{{hb_slot}}`), isolate for `{target_label}` (`target_anim_id={anim_id or '<aid>'}` so shared moves are untouched), then update `attack_hdr.damage`."
                            if en else
                            f"  - {tag}) {brief}：先检查该攻击帧判定槽是否被其他招式共用（`GET /api/v1/projects/{pid or '<pid>'}/hitboxes/{{hb_slot}}`），写回时传入 `target_anim_id={anim_id or '<aid>'}` 自动分配独立判定槽（绝不连带影响其他招式），再修改 `attack_hdr.damage`。"
                        )
                    else:
                        subs.append(
                            f"  - {tag}) {brief}: select the active attack keyframe, confirm [Single Move Only / Auto-Isolate Shared Slot] is active in [Hitbox & Damage], and update `attack_hdr.damage`."
                            if en else
                            f"  - {tag}) {brief}：选中带红色攻击框的有效帧，在右侧【判定与伤害】确认已开启「🔒 仅改本招（自动独立拆分）」（避免牵连共用判定槽的其他招式），再修改伤害 `attack_hdr.damage`。"
                        )
                elif a_name == "hitbox":
                    subs.append(
                        f"  - {tag}) {brief}: isolate any shared hitbox slot for `{target_label}` first, then adjust `attack_boxes`."
                        if en else
                        f"  - {tag}) {brief}：先确认已开启独立判定槽隔离，再调整 `attack_boxes` 攻击框范围。"
                    )
            if total_inv:
                subs.append(
                    "  - Overall invariant: verify final `total_frames` equals vanilla baseline (startup delta + recovery delta == 0)."
                    if en else
                    "  - 整体约束核对：完成上述两步后核对总帧数/总时长必须与原版完全一致（起手与收招的增减相互抵消）。"
                )
            return subs

        if conflict_blocked:
            _emit_blocked_conflict_steps()
        elif tr_status in ("ambiguous", "unselected") or (tr_status == "conflict" and not anim_id):
            cands = (target_resolution or {}).get("candidates") or []
            cand_txt = " / ".join(f"{c['name_zh']} ({c['input']})" for c in cands[:4])
            if is_en:
                lines.extend([
                    "- Step 1 (Confirm Target Move First — Do NOT edit yet): The exact move or property (startup / recovery / damage / hitbox) is not locked yet.",
                    f"- Ask me to confirm which move ({cand_txt or 'e.g. Standing Heavy 5A / Standing Light 5B / Crouching Heavy 2A'}) and which property to adjust before issuing concrete edits.",
                ])
            else:
                lines.extend([
                    "- 第 1 步（先确认目标招式，暂不发出修改指令）：当前尚未锁定具体招式或要改哪一项属性。",
                    f"- 请先让我从候选招式（{cand_txt or '站立重拳 (5A) / 站立轻拳 (5B) / 蹲下重拳 (2A)'}）里选定一招，并明确是要调「起手/前摇」「收招/后摇」「伤害」还是「判定范围」，确认后再动手。",
                ])
        elif agent_mode == "web_chat":
            if is_en:
                step1 = (
                    f"- Step 1 (Create Draft First): In Character Studio Starter Home, click [Create Draft for This Move] (or topbar [Mod Vanilla] -> pick {fighter_label} -> [Balance / Frames / Hitboxes Only]), then open [Animations & Hitboxes] and select {target_label}."
                    if not pid
                    else f"- Step 1 (Open Move): In Character Studio, open project \"{pid}\", switch to [Animations & Hitboxes], and select {target_label}."
                )
                if is_multi_asp:
                    sub_lines = _render_multi_substeps(en=True, local_mode=False)
                    s3_block = ["- Step 3 (Apply All Paired Trade-off Adjustments Together — Do NOT drop either half):"] + sub_lines + ["- Click [Save] after finishing all sub-steps."]
                    s4 = f"- Step 4 (Before/After & Playtest Check): Verify EVERY requested trade-off change took effect together while keeping {keep_str} untouched (and verify zero splash to other moves sharing a hitbox slot), then click [Playtest]."
                    s5 = "- Step 5 (Bring Back): Tell me before/after numbers for each changed attribute and whether the trade-off feels fair in playtest."
                    lines.extend([step1, "- Step 2 (Snapshot First): Click [Save Snapshot] so you can revert or compare before/after anytime.", *s3_block, s4, s5])
                else:
                    if primary_asp == "damage" and not (set(t_asps) & {"startup", "active", "recovery"}):
                        s3 = "- Step 3 (Adjust Damage Only — Isolate Shared Hitbox & Do NOT touch `dur`): Pick the active attack keyframe(s) with red attack hitboxes, confirm [Single Move Only / Auto-Isolate Shared Slot] is active in [Hitbox & Damage] so other moves sharing that slot stay untouched, change `attack_hdr.damage` as requested (keep all keyframe `dur` untouched), and click [Save]."
                        s4 = f"- Step 4 (Before/After & Playtest Check): Confirm total/startup/active/recovery frames stayed identical, only {target_label} damage changed (zero splash to other moves), and {keep_str} stayed untouched; then click [Playtest] and verify hit damage feel."
                        s5 = "- Step 5 (Bring Back): Tell me (a) old vs new damage & hit HP drop, (b) confirm frame timing & other moves did not change, and (c) whether the new damage feels fair."
                    elif primary_asp == "startup":
                        s3 = "- Step 3 (Adjust Startup Frames Only): Switch the right inspector to [Keyframe Script], pick ONLY the startup keyframe(s) BEFORE the active hitbox frames, adjust `dur` as requested (keep active frames, recovery frames, and damage untouched), and click [Save]."
                        s4 = f"- Step 4 (Before/After & Playtest Check): Open [Before/After Compare] to confirm startup & total frames changed as requested while {keep_str} stayed identical, then click [Playtest] to check attack speed and counterplay."
                        s5 = "- Step 5 (Bring Back): Tell me (a) old vs new startup frames, (b) confirm recovery & damage stayed untouched, and (c) whether the faster/slower startup feels fair."
                    elif primary_asp == "hitbox":
                        s3 = "- Step 3 (Adjust Hitbox Geometry Only): Pick the active attack keyframe(s), confirm [Single Move Only / Auto-Isolate Shared Slot] is active, adjust only the red attack box bounds (`attack_boxes`) (keep frame `dur` and damage untouched unless requested), and click [Save]."
                        s4 = f"- Step 4 (Before/After & Playtest Check): Verify attack reach changed as intended while {keep_str} stayed identical, then click [Playtest] to test spacing."
                        s5 = "- Step 5 (Bring Back): Tell me whether reach feels right at mid/close range without breaking fairness."
                    elif primary_asp == "active":
                        s3 = "- Step 3 (Adjust Active Frames Only): Switch the right inspector to [Keyframe Script], pick ONLY the active hitbox keyframe(s), adjust `dur` as requested (keep startup, recovery, and damage untouched), and click [Save]."
                        s4 = f"- Step 4 (Before/After & Playtest Check): Confirm active frame count changed while {keep_str} stayed identical, then click [Playtest]."
                        s5 = "- Step 5 (Bring Back): Tell me old vs new active frames and how hit timing feels."
                    else:
                        s3 = "- Step 3 (Adjust Recovery Frames): Switch the right inspector to [Keyframe Script], pick the recovery keyframe(s) after the active hitbox frames, adjust duration (`dur`) as requested, and click [Save]."
                        s4 = f"- Step 4 (Before/After Check): Open the [Before/After Compare] panel to confirm total & recovery frames and earliest actionable / guard timing changed as expected while {keep_str} stayed identical, then click [Playtest] and check whiff recovery feel and opponent counterplay."
                        s5 = "- Step 5 (Bring Back): Tell me (a) old vs new recovery frames, (b) whether recovery feels better, and (c) whether opponents still have fair counterplay."
                    lines.extend([step1, "- Step 2 (Snapshot First): Click [Save Snapshot] so you can revert or compare before/after anytime.", s3, s4, s5])
            else:
                step1 = (
                    f"- 第 1 步（先建立草稿并定位招式）：在角色工坊首页目标卡点击【用这个动作建草稿】（或点顶部【改原版技能】选「{fighter_label}」并选「仅改数值 / 帧数 / 判定 / 物理」），建好后在【动画与判定】选中 {target_label}。"
                    if not pid
                    else f"- 第 1 步（定位招式）：在当前工程「{pname}」切换到【动画与判定】板块，选中 {target_label}。"
                )
                if is_multi_asp:
                    sub_lines = _render_multi_substeps(en=False, local_mode=False)
                    s3_block = ["- 第 3 步（按取舍成对完成全部关联改动，缺一不可）："] + sub_lines + ["- 全部子步骤改完后点击【保存】。"]
                    s4 = f"- 第 4 步（前后对比与试玩核对）：查看【前后对比】核对每一项取舍数值都按预期生效且保持{keep_str}不动（同时确认没有连带修改共用判定槽的其他招式）；再点【内存试玩】感受整体得失平衡。"
                    s5 = "- 第 5 步（带回最少反馈）：试完告诉我各项修改前后的实际数值、整体约束是否守住，以及这个取舍在实战中是否合理。"
                    lines.extend([step1, "- 第 2 步（先留快照）：点击【保存快照】，方便随时前后对比或一键回退。", *s3_block, s4, s5])
                else:
                    if primary_asp == "damage" and not (set(t_asps) & {"startup", "active", "recovery"}):
                        s3 = "- 第 3 步（仅调整伤害数值，自动独立拆分共享槽且严禁改动任何帧数）：在【动画与判定】选中带红色攻击框的有效帧，在右侧【判定与伤害】确认保持「🔒 仅改本招（自动独立拆分）」（防止连带修改共用该判定槽的其他招式），只修改攻击伤害（`attack_hdr.damage`），不要改动任何关键帧持续时间，然后点击【保存】。"
                        s4 = f"- 第 4 步（前后对比与试玩核对）：确认总帧/起手/有效/收招帧数与原版完全一致、仅 {target_label} 的伤害按预期变化且零连带影响其他招式（同时保持{keep_str}不动）；再点【内存试玩】实测命中掉血量是否符合预期。"
                        s5 = "- 第 5 步（带回最少反馈）：试完告诉我① 配置伤害与命中前后的实际掉血量变化 ② 帧数节奏与其他招式是否完全未变 ③ 伤害幅度会不会过高或偏低，下一轮继续微调。"
                    elif primary_asp == "startup":
                        s3 = "- 第 3 步（仅调整起手/前摇帧数）：在右侧切到【关键帧脚本】，只选中攻击有效帧**之前**的起手/前摇帧，按需求调整持续帧数（`dur`），保持有效帧、收招帧与伤害完全不动，然后点击【保存】。"
                        s4 = f"- 第 4 步（前后对比与试玩核对）：查看【前后对比】面板确认起手与总帧变化且{keep_str}完全未动；再点【内存试玩】感受出招速度与对手反应窗口。"
                        s5 = "- 第 5 步（带回最少反馈）：试完告诉我① 原起手帧数与新起手帧数 ② 收招与伤害是否保持原样 ③ 出招速度是否顺手、会不会让对手来不及反应。"
                    elif primary_asp == "hitbox":
                        s3 = "- 第 3 步（仅调整攻击判定范围）：在【动画与判定】选中带红色攻击框的有效帧，确认保持「🔒 仅改本招（自动独立拆分）」，拖动红色攻击框或在右侧【判定与伤害】微调 `attack_boxes` 坐标与尺寸（不改帧数与伤害），然后点击【保存】。"
                        s4 = f"- 第 4 步（前后对比与试玩核对）：确认攻击判定范围按需求变化且{keep_str}未动；再点【内存试玩】测试不同站位距离的命中感。"
                        s5 = "- 第 5 步（带回最少反馈）：试完告诉我中近距离是否更容易打中、有没有出现隔空误判。"
                    elif primary_asp == "active":
                        s3 = "- 第 3 步（仅调整有效判定帧数）：在右侧切到【关键帧脚本】，只选中带红色攻击框的有效帧调整持续帧数（`dur`），保持起手、收招与伤害不动，然后点击【保存】。"
                        s4 = f"- 第 4 步（前后对比与试玩核对）：确认有效帧变化且{keep_str}未动；再点【内存试玩】感受持续命中窗口。"
                        s5 = "- 第 5 步（带回最少反馈）：试完告诉我原有效帧与新有效帧及实战命中感受。"
                    elif primary_asp == "recovery":
                        s3 = "- 第 3 步（仅调整收招/后摇帧数）：在右侧切到【关键帧脚本】，选中攻击有效帧之后的收招帧，按需求调整持续帧数（`dur`），然后点击【保存】。"
                        s4 = f"- 第 4 步（前后对比与试玩核对）：查看【前后对比】面板确认总帧与收招变化且{keep_str}未动；再点【内存试玩】实测打空后的恢复时机（`guard` / `actionable`），感受对手是否仍有合理反打空间。"
                        s5 = "- 第 5 步（带回最少反馈）：试完告诉我① 原收招帧数与新收招帧数 ② 打空后恢复手感是否变轻快 ③ 会不会太强导致对手来不及反打，下一轮我们继续微调。"
                    else:
                        s3 = "- 第 3 步（按指定属性精准修改）：仅调整本轮明确要求修改的那一项参数（帧数或判定/伤害），不要顺带改动无关属性，然后点击【保存】。"
                        s4 = f"- 第 4 步（前后对比与试玩核对）：查看【前后对比】确认只有预期项发生变化且{keep_str}未动；再点【内存试玩】验证实际手感。"
                        s5 = "- 第 5 步（带回最少反馈）：试完告诉我修改前后实际对比效果与仍需调整的瞬间。"
                    lines.extend([step1, "- 第 2 步（先留快照）：点击【保存快照】，方便随时前后对比或一键回退。", s3, s4, s5])
        else:
            # Local Agent mode — strictly match `edit_spec` (including multi-aspect tradeoffs & B01 shared hitbox isolation)!
            if is_en:
                prefix_new = f"First create a clean vanilla tuning draft for {fighter_label} (`POST /api/v1/projects/from-vanilla`, `skill_mode='vanilla'`), then " if not pid else ""
                if is_multi_asp:
                    sub_lines = _render_multi_substeps(en=True, local_mode=True)
                    lines.extend([
                        f"- {prefix_new}apply ALL paired trade-off edits on {target_label} (keep {keep_str} untouched):",
                        *sub_lines,
                        "- Output a complete before/after table covering every changed attribute, total frames, and verifying zero unrequested splash to other moves.",
                        "- Run goal-aware runtime verification (passing confirmed intent) covering whiff timing, calibrated hit damage, and at least one preserved vanilla move.",
                    ])
                elif primary_asp == "damage" and not (set(t_asps) & {"startup", "active", "recovery"}):
                    lines.extend([
                        f"- {prefix_new}first inspect shared hitbox references (`GET /api/v1/projects/{pid or '<pid>'}/hitboxes/{{hb_slot}}`), then modify ONLY {target_label}'s attack damage via `PUT /api/v1/projects/{pid or '<pid>'}/hitboxes/{{hb_slot}}` WITH `target_anim_id={anim_id or '<aid>'}` so the shared hitbox slot is automatically isolated exclusively for {target_label} (zero splash to other moves!). Do NOT modify any keyframe `dur`; keep {keep_str} untouched.",
                        "- Output a clear before/after damage diff for this move AND prove both frame counts AND all other moves (including any move that previously shared the slot) remained 100% identical.",
                        "- Run goal-aware calibrated baseline-vs-candidate runtime hit comparison confirming damage changed as requested + at least one preserved vanilla move, then let me playtest before any final activation.",
                    ])
                elif primary_asp == "startup":
                    lines.extend([
                        f"- {prefix_new}modify ONLY the startup keyframe(s) BEFORE active hitbox frames of {target_label} (via `PUT /api/v1/projects/{pid or '<pid>'}/animations/{anim_id}`), keeping {keep_str} untouched.",
                        "- Output a clear before/after diff (startup, active, recovery, total frames — proving recovery & damage stayed identical).",
                        "- Run calibrated runtime verification covering whiff & hit comparison + at least one preserved vanilla move.",
                    ])
                elif primary_asp == "hitbox":
                    lines.extend([
                        f"- {prefix_new}first inspect shared hitbox references and pass `target_anim_id={anim_id or '<aid>'}` when modifying ONLY the attack hitbox bounds (`attack_boxes`) of {target_label}, keeping {keep_str} untouched.",
                        "- Output a clear before/after hitbox bounds diff and confirm frame counts, damage, and other moves stayed identical.",
                        "- Run calibrated runtime hit reach verification + at least one preserved vanilla move.",
                    ])
                else:
                    lines.extend([
                        f"- {prefix_new}modify ONLY {target_label} ({ASPECT_LABELS.get(primary_asp, {}).get('en', 'requested property')}) via `PUT /api/v1/projects/{pid or '<pid>'}/animations/{anim_id}` or revisioned save, keeping {keep_str} untouched.",
                        "- Show a clear before/after diff (startup, active, recovery, total frames, and estimated earliest actionable frame).",
                        "- Run calibrated runtime verification covering BOTH whiff and hit damage on this move + at least one preserved vanilla move, then let me playtest before any final activation.",
                    ])
            else:
                prefix_new = f"如尚未建立个人草稿，先为「{fighter_label}」创建原版微调工程（`POST /api/v1/projects/from-vanilla`, `skill_mode='vanilla'`），然后" if not pid else ""
                if is_multi_asp:
                    sub_lines = _render_multi_substeps(en=False, local_mode=True)
                    lines.extend([
                        f"- {prefix_new}在 {target_label} 上成对落实全部取舍改动（不可漏掉任何一项，保留{keep_str}不动）：",
                        *sub_lines,
                        "- 输出完整的前后对比（每项改动属性、总帧数、伤害配置及确认其余招式零连带修改）。",
                        "- 按本轮确认目标运行诚实分维验收（核对挥空节奏、校准命中伤害与至少一个保留原版招式），说明哪些仍需我试玩。",
                    ])
                elif primary_asp == "damage" and not (set(t_asps) & {"startup", "active", "recovery"}):
                    lines.extend([
                        f"- {prefix_new}先查询目标攻击帧判定槽的共用引用（`GET /api/v1/projects/{pid or '<pid>'}/hitboxes/{{hb_slot}}`），再调用 `PUT /api/v1/projects/{pid or '<pid>'}/hitboxes/{{hb_slot}}` 并传入 `target_anim_id={anim_id or '<aid>'}` 与 `base_revision`（自动分配独立判定槽，绝不连带改动共用该槽位的其他招式），仅修改 `attack_hdr.damage`，严禁改动任何关键帧持续时间，保留{keep_str}不动。",
                        "- 输出修改前后的伤害数值对比，并证明起手 / 有效 / 收招 / 总帧数以及原本共用该判定槽的其他招式配置均 100% 未变。",
                        "- 跑同距离原版 vs 当前的校准命中伤害对照（确认实机扣血按预期变化）与至少一个保留原版招式的实机核验，说明哪些仍需我试玩。",
                    ])
                elif primary_asp == "startup":
                    lines.extend([
                        f"- {prefix_new}仅修改 {target_label} 攻击有效帧**之前**的起手/前摇关键帧时长（优先走局部动画接口或携带 `base_revision`），保留{keep_str}不动。",
                        "- 输出前后关键帧对比（起手 / 有效 / 收招 / 总帧数，明确确认收招与伤害配置完全未变）。",
                        "- 跑本招式打空、同条件命中伤害对照与至少一个保留原版招式的实机核验，说明哪些仍需我试玩。",
                    ])
                elif primary_asp == "hitbox":
                    lines.extend([
                        f"- {prefix_new}先查询共用判定槽引用并传入 `target_anim_id={anim_id or '<aid>'}` 自动独立拆分，仅修改 {target_label} 的攻击判定框范围（`attack_boxes`），保留{keep_str}不动。",
                        "- 输出前后判定框坐标变化，并确认帧数、伤害与其他招式完全未变。",
                        "- 跑校准距离命中范围对照与至少一个保留原版招式的实机核验，说明哪些仍需我试玩。",
                    ])
                elif primary_asp == "active":
                    lines.extend([
                        f"- {prefix_new}仅修改 {target_label} 攻击有效帧的持续帧数（优先走局部动画接口或携带 `base_revision`），保留{keep_str}不动。",
                        "- 输出前后关键帧对比（起手 / 有效 / 收招 / 总帧数）与校准命中核验。",
                    ])
                else:
                    asp_note = f"的{ASPECT_LABELS[primary_asp]['zh']}" if primary_asp in ASPECT_LABELS else ""
                    lines.extend([
                        f"- {prefix_new}仅修改 {target_label}{asp_note}（优先走局部动画接口或携带 `base_revision`），保留{keep_str}不动。",
                        "- 输出前后关键帧对比（起手 / 有效 / 收招 / 总帧数，以及打空后约第几帧可操作）。",
                        "- 跑本招式打空、同条件命中伤害对照与至少一个保留原版招式的实机核验，说明哪些仍需我试玩。",
                    ])
    elif route == "original":
        if is_en:
            lines.extend([
                "- Step 1 (Concept Trade-offs First): Propose 2 contrasting gameplay-decision directions (NOT generic all-in-one kits). For each option, explain: core strength, clear risk/cost, and opponent counterplay.",
                "- Step 2 (Small Sample Pack): Once I pick a direction, build ONLY a 5-pose game-resolution sample pack (Idle, Walk, Heavy Attack, Hurt, Signature Move) + 1 core mechanic playable test so I can judge look & feel before bulk frames.",
                "- Step 3 (No Forced Quota): Only build the move slots that serve this fighter's identity — no mandatory slot count or multi-hit cutscene quota.",
                "- Step 4 (Verify & Iterate): Check pixel/proportion consistency, hitbox fit, honest content integrity, and real combat scenarios, then gather my playtest feedback for Round 2 refinement.",
            ])
        else:
            lines.extend([
                "- 第 1 步（先定玩法取舍）：先给我 2 个风格截然不同的核心玩法提案（不做凑数全家桶），每个提案明确写出：核心卖点、自身代价/风险、以及对手的反制方式。",
                "- 第 2 步（先出小样试手感）：我拍板后，先做 5 个关键动作的实机分辨率小样（待机 / 行走 / 重击 / 受击 / 招牌技）加上 1 个核心招牌机制跑进试玩，确认美术与手感后再铺全量动作。",
                "- 第 3 步（不强行凑槽位）：只保留服务角色特色的招式，不强行凑齐固定招式数或固定段数演出。",
                "- 第 4 步（真实复核再精修）：核对比例脚底线、判定贴合与实机招式表现，等我试玩反馈后进入下一轮精修。",
            ])
        if mechanics:
            m_str = " / ".join((MECHANIC_LABELS.get(m) or {}).get(lang, m) for m in mechanics)
            lines.append(f"- Requested signature mechanic(s): {m_str}" if is_en else f"- 我勾选想玩的特色机制：{m_str}")
        if physique and physique in PHYSIQUE_LABELS:
            lines.append(
                f"- Preferred physique reference: {PHYSIQUE_LABELS[physique]['en']}"
                if is_en
                else f"- 期望体型参考：{PHYSIQUE_LABELS[physique]['zh']}"
            )
        if voice_plan and voice_plan not in ("none", "keep_vanilla"):
            lines.append(
                f"- Voice preference: {voice_plan}" if is_en else f"- 配音偏好：{voice_plan}"
            )
    elif route == "vanilla_skill_mod" or route == "skill_forge":
        if is_en:
            lines.extend([
                "- Propose or confirm the exact move changes and how untouched vanilla moves stay intact.",
                "- Start with the single signature move/mechanic first, validate with Skill-Forge linter (0 errors), and run focused real scenarios (including positive trigger, negative/control branch, and preserved vanilla moves).",
                "- Let me playtest and give feedback before adding more moves or activating in Launcher.",
            ])
        else:
            lines.extend([
                "- 先明确要改哪几招、怎么改，以及未改原版招式如何保持原味。",
                "- 先做出 1 个最核心的新招/魔改机制，通过 Skill-Forge 硬件体检（0 错误），并同时验本招式触发、对照/前置分支与保留原版招。",
                "- 交给我试玩并记录反馈，再决定是否加招或设为启用。",
            ])
        if mechanics:
            m_str = " / ".join((MECHANIC_LABELS.get(m) or {}).get(lang, m) for m in mechanics)
            lines.append(f"- Requested mechanic idea(s): {m_str}" if is_en else f"- 我勾选想尝试的机制：{m_str}")
    elif route == "hd_skin":
        if agent_mode == "web_chat":
            if is_en:
                lines.extend([
                    "- Step 1: In HD Pack Studio, pick the target vanilla fighter and export the 4x4 reference grid.",
                    "- Step 2: Lock style on Portrait + Sheet 1 first (compare side-by-side against the vanilla silhouette & foot anchor before drawing remaining sheets).",
                    "- Step 3: Import sliced sheets into HD Pack Studio, run [Align to Vanilla Geometry], and check [Geometry Audit] (no frame size jump or anchor drift).",
                    "- Step 4: Test in OpenGL 3.3 playtest and check crispness in idle, walk, crouch, and super flash; bring back any frames that feel off-scale or misaligned.",
                ])
            else:
                lines.extend([
                    "- 第 1 步：在高清工坊选中要换皮的原版角色，先导出 4×4 动作参考网格。",
                    "- 第 2 步：先做头像 + Sheet 1 关键动作小样，确认风格、脸型、配色和动作比例都满意后再画其余分页。",
                    "- 第 3 步：在高清工坊导入切片后，点击【对齐原版几何】并查看【几何专项检查】，确认没有忽大忽小或脚底漂移。",
                    "- 第 4 步：进实机试玩看待机、走路、下蹲与必杀闪光时的清晰度；把觉得不对劲的动作编号带回来定向微调。",
                ])
        else:
            if is_en:
                lines.extend([
                    "- Lock Portrait + Sheet 1 visual sample with me FIRST before generating all remaining sheets.",
                    "- After slicing (`/poses/import-sheet`), run `align_vanilla_geometry` and verify specialized `geometry_audit` passes (`checked_poses > 0`, zero outliers) — do NOT treat pack total score alone as proof of geometry fit.",
                    "- Verify with real OpenGL 3.3 playtest screenshot showing current candidate frames (not merely stacked base pack frames).",
                ])
            else:
                lines.extend([
                    "- 先出头像 + Sheet 1 小样给我确认造型，再铺其余分页。",
                    "- 切片导入后必须运行 `align_vanilla_geometry` 并核对独立的 `geometry_audit`（确认已检帧数 > 0 且无异常离群帧，不能只看总分）。",
                    "- 用真实 OpenGL 3.3 试玩截图确认生效的是当前候选包本身，再交给我核对。",
                ])
    elif route == "stage" or (studio == "stage" and _stage_wants_weather_only(goal, project)):
        weather_only = _stage_wants_weather_only(goal, project)
        want_gims = False if weather_only else _stage_wants_gimmicks(goal, project)
        want_bgm = False if weather_only else _stage_wants_bgm(goal, project)
        want_weather = True if weather_only else _stage_wants_weather(goal, project)
        task_obj["stage_options"] = {
            "weather_only": weather_only,
            "gimmicks_requested": want_gims,
            "bgm_requested": want_bgm,
            "weather_requested": want_weather,
        }
        if weather_only:
            # C05: Only adjust weather on existing stage — NEVER ask to re-import layers, add gimmicks, or remake BGM!
            if agent_mode == "web_chat":
                if is_en:
                    lines.extend([
                        f"- Step 1 (Select Current Stage): Stay on stage project \"{pid or pname or 'current stage'}\" and keep existing far/foreground art untouched.",
                        "- Step 2 (Weather Only): Switch to the [Lighting & Weather] tab, change weather type to Rain (and tune density/brightness if needed), keeping all existing layers, terrain gimmicks, and BGM untouched.",
                        "- Step 3 (Clear vs Rain Contrast): Compare clear vs rain preview readability (HUD, fighter silhouettes, and projectiles), then click [Save Config].",
                        "- Step 4 (Bring Back): Tell me whether rain density or brightness obscures fighters/projectiles so we can fine-tune.",
                    ])
                else:
                    lines.extend([
                        f"- 第 1 步（选定当前地图）：保持在当前地图工程「{pname or pid or '当前地图'}」内，完整保留现有远景/前景画面不动。",
                        "- 第 2 步（仅调整天气）：切换到【光影天气】板块，把天气切换为「下雨」（按需微调密度/亮度），保持原有机关配置与背景音乐完全不动。",
                        "- 第 3 步（晴雨对照与保存）：在舞台画布中对比晴天与雨天的人物剪影、投射物与 HUD 可读性（晴雨对照），确认满意后点击【保存配置】。",
                        "- 第 4 步（带回最少反馈）：告诉我雨势是否太密或画面偏暗，方便下一轮只微调天气参数。",
                    ])
            else:
                if is_en:
                    lines.extend([
                        f"- Modify ONLY `visual.weather_type` (and weather intensity if needed) on existing stage \"{pid or '<pid>'}\" using `base_revision` — do NOT replace Plane B/A layers, do NOT add/change gimmicks, and do NOT replace BGM.",
                        "- Compare clear vs rain readability and verify all layers, gimmicks, and audio config stayed identical.",
                    ])
                else:
                    lines.extend([
                        f"- 仅在当前地图「{pid or '<pid>'}」上基于 `base_revision` 修改天气参数（`visual.weather_type` 等），保持现有图层、原有机关与配乐完全不动（不重画图层、不增减机关、不重做 BGM）。",
                        "- 输出晴雨对比效果并确认图层摘要、机关与配乐零意外改动。",
                    ])
        elif agent_mode == "web_chat":
            if is_en:
                lines.extend([
                    "- Step 1 (Dual-Plane Canvas): In Stage Studio's [Stage Canvas] tab, upload or generate Plane B (2048x1024 far background) and Plane A (foreground with clear sky over the fighting floor).",
                    "- Step 2 (Clean Seams & Readability): Run [Horizontal Seamless] on Plane B and [Strip Sky] on Plane A if needed; toggle [Seam Check] and [Safe Zone] to verify top HUD & projectile readability, weather on/off (clear vs rain) contrast, and clean footing on both back and front lanes.",
                    f"- Step 3 (Optional Extras): Weather ({'requested — compare clear vs weather readability' if want_weather else 'optional — skip unless wanted'}), Terrain Gimmicks ({'requested' if want_gims else 'optional — keep visual-only, do NOT add rules/gimmicks'}), Custom BGM ({'requested' if want_bgm else 'optional — keep vanilla music'}).",
                    "- Step 4 (Preview & Feedback): Pan the stage preview & run playtest preview to check background distraction, projectile contrast, and floor footing, then tell me what feels too bright, cluttered, or misaligned.",
                ])
            else:
                lines.extend([
                    "- 第 1 步（双层画布）：在地图工坊的【舞台画布】板块导入或生成 2048×1024 远景 Plane B 与前景 Plane A（前景天空透空、主战地面清晰）。",
                    "- 第 2 步（接缝、晴雨对比与可读性核对）：按需点击【水平无缝融合】与【一键抠除天空】，勾选【接缝检查】与【安全区参考线】，确认顶部 HUD 与投射物可读性、晴雨对比下的画面层次，以及前后线双线落脚贴地。",
                    f"- 第 3 步（全部按需可选）：天气效果（{'本轮需要，请对比晴雨可见度' if want_weather else '可选，不需要可保持无天气'}）、地形机关（{'本轮需要' if want_gims else '纯视觉舞台不改对战规则，无需添加机关'}）、自定义 BGM（{'本轮需要' if want_bgm else '可选，不需要可直接保留原版音乐'}）。",
                    "- 第 4 步（试看与反馈）：拖动镜头预览或进实机看看背景是否抢镜、投射物是否清楚、前后线站位是否发飘，把不满意的地方告诉我继续微调。",
                ])
        else:
            if is_en:
                lines.extend([
                    "- Build/refine 2048x1024 Plane B (seamless RGB) and Plane A (RGBA with clean sky cutout), ensuring HUD readability, seam cleanliness, and fighter footing.",
                    f"- Optional features: Weather={'enabled/requested' if want_weather else 'optional (keep none if not requested)'}, Gimmicks={'verify each enabled gimmick individually' if want_gims else 'not requested (keep pure visual stage; gimmick check = not_applicable)'}, BGM={'include custom WAV and leave human listen pending' if want_bgm else 'not requested (keep vanilla BGM)'}.",
                    "- Verify via `/audit` and headless OpenGL 3.3 screenshot (`tex_b` & `tex_a` loaded + visual check) before asking me to review.",
                ])
            else:
                lines.extend([
                    "- 制作/精修 2048×1024 双层画布（Plane B 无缝远景 + Plane A 透空前景），重点保证人物可读性、左右无缝与前后线落脚。",
                    f"- 可选项按需开启：天气={'按需求配置' if want_weather else '未要求则保持关闭'}；地形机关={'启用后需逐个机关独立核验，不能只看总触发数' if want_gims else '未要求则保持纯视觉舞台（机关项标记为不适用）'}；BGM={'按需求导入并标注待人工试听' if want_bgm else '未要求则保留原版配乐'}。",
                    "- 用 `/audit` 和无头 OpenGL 3.3 实机截图核对 `tex_b`/`tex_a` 与画面效果，再交给我评价。",
                ])
    else:
        # continue / section
        tr_status = (target_resolution or {}).get("status", "resolved" if anim_id else "unselected")
        target_label = f"#{anim_id}" + (f" ({anim_name})" if anim_name else "") if anim_id else ""
        t_asps = list((edit_spec or {}).get("target_aspects") or [])
        actions_c = list((edit_spec or {}).get("actions") or [])
        primary_asp = t_asps[0] if t_asps else ""
        is_multi_c = len(t_asps) >= 2
        keep_str = _build_preserve_clause(edit_spec, en=is_en)
        if conflict_blocked:
            _emit_blocked_conflict_steps()
        elif tr_status == "ambiguous" or (tr_status == "conflict" and not anim_id):
            cands = (target_resolution or {}).get("candidates") or []
            cand_txt = " / ".join(f"{c['name_zh']} ({c['input']})" for c in cands[:4])
            lines.append(
                f"- First confirm which move to edit ({cand_txt}) before making any write."
                if is_en
                else f"- 先确认这一轮要改的具体招式（{cand_txt}），未确认前暂不动手写回。"
            )
        elif agent_mode == "web_chat":
            asp_desc = (
                " + ".join(_format_action_brief(a, en=is_en) for a in actions_c)
                if is_multi_c
                else ASPECT_LABELS.get(primary_asp, {}).get("en" if is_en else "zh", "")
            )
            iso_note = (
                " (keep [Single Move Only / Auto-Isolate Shared Slot] active when editing damage/hitboxes)"
                if ("damage" in t_asps or "hitbox" in t_asps) and is_en
                else ("（改伤害或判定时请确认保持「🔒 仅改本招（自动独立拆分）」，避免连带改动其他招式）" if ("damage" in t_asps or "hitbox" in t_asps) else "")
            )
            if is_en:
                lines.extend([
                    f"- Work strictly inside the currently open project{(' on ' + target_label) if target_label else ''}{(' (' + asp_desc + ')') if asp_desc else ''}{iso_note} (do NOT start a new project; keep {keep_str} untouched).",
                    "- Give me the exact UI clicks to adjust every requested item, how to compare before/after, and what to check in playtest.",
                ])
            else:
                lines.extend([
                    f"- 严格在当前已打开的工程{('中修改 ' + target_label) if target_label else '和焦点范围内微调'}{('的 ' + asp_desc) if asp_desc else ''}{iso_note}（沿用当前工程，不要重开新档，保留{keep_str}不动）。",
                    "- 给我明确的工坊界面点选步骤、前后对比方法，以及试玩时需要留意的判断点。",
                ])
        else:
            asp_desc = (
                " + ".join(_format_action_brief(a, en=is_en) for a in actions_c)
                if is_multi_c
                else ASPECT_LABELS.get(primary_asp, {}).get("en" if is_en else "zh", "")
            )
            iso_note = (
                f" — pass `target_anim_id={anim_id or '<aid>'}` on hitbox edits to isolate any shared slot"
                if ("damage" in t_asps or "hitbox" in t_asps) and is_en
                else (f"（修改判定或伤害时务必传 `target_anim_id={anim_id or '<aid>'}` 自动独立拆分共享判定槽）" if ("damage" in t_asps or "hitbox" in t_asps) else "")
            )
            if is_en:
                lines.extend([
                    f"- Work strictly on the existing project above using its `base_revision`{(' — modify ONLY ' + target_label) if target_label else ''}{(' (' + asp_desc + ')') if asp_desc else ''}{iso_note} (do NOT create a fresh project or clone a starter template; keep {keep_str} untouched).",
                    "- Touch only the requested scope, save a snapshot before editing, verify every changed attribute before/after (and confirm zero splash to other moves), and summarize what improved for my next playtest.",
                ])
            else:
                lines.extend([
                    f"- 直接在当前工程上基于 `base_revision` 增量精修{('，修改 ' + target_label) if target_label else ''}{('的 ' + asp_desc) if asp_desc else ''}{iso_note}（不要重开新档或重套模板，保留{keep_str}不动）。",
                    "- 先留快照、只改本轮允许范围、给出修改前后对比（含受影响招式核对）与验收结果，交给我复试。",
                ])

    # Art relay block for local_no_image ONLY when art is actually needed!
    if art_relay_needed:
        lines.append("")
        lines.extend(_art_relay_section(route, lang, studio))

    prompt_text = "\n".join(lines).strip() + "\n"
    return {
        "ok": True,
        "schema": SCHEMA_VERSION,
        "task": task_obj,
        "prompt": prompt_text,
    }
