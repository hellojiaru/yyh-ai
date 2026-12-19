# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Declarative Scenario Planner & Semantic Verdict Engine for Character Verification (v2.2).

Decouples THREE previously conflated responsibilities:
  1. `plan_verification_scenarios(proj, ...)` — freezes exact `case_id` list, preconditions,
     inputs, branches (e.g. reflect + melee counter + late-window control, or Phase-2 conditional
     3-branch matrix), without silent truncation at 11/12 scenarios.
  2. Execution backends (BizHawk Lua harness OR Pure-RAM Native Libretro Core worker) — purely
     collect 68000 WRAM timelines, states, anims, `$4C` tags, SUB_12/dynamic-pool markers, and PNGs.
  3. `evaluate_scenario_trace(scenario, trace, baseline_trace=None)` — verifies precondition,
     target event in window, expected outcome, and absence of forbidden events.
"""
from __future__ import annotations

from typing import Any

from .m68k_parametric import SKILL_ORDER, normalize_skills_commands
from .native_skills import NATIVE_MOVE_SPECS, _infer_native_override_cmd


# Opponent hurt / hitstun / thrown / knockdown 68000 states in Treasure's 1994 engine
# Note: 0x04 (light hitstun) and 0x05 (heavy hitstun) are real hit-reaction states observed in live RAM!
_P2_HIT_REACTION_STATES = {"0x04", "0x05", "0x06", "0x07", "0x08", "0x09", "0x0A", "0x0C", "0x0D", "0x0E"}
_P2_GUARD_STATES = {"0x10", "0x11"}
_P2_REACTION_STATES = _P2_HIT_REACTION_STATES
_NEUTRAL_NORMAL_ANIMS = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 128, 129, 130, 131, 132, 134}

# Explicit, verified input macros for common ground/air normals & throw.
# NEVER silently fall back to "5A" for animations outside this table!
ANIM_INPUT_MAP: dict[int, dict[str, Any]] = {
    128: {"macro": "5B", "label": "轻拳 (5B)", "probe_distances": [60, 56, 52, 48, 44, 68, 40, 36]},
    129: {"macro": "6B", "label": "前轻攻击 (6B)", "probe_distances": [64, 56, 52, 48, 72, 44, 40]},
    130: {"macro": "5A", "label": "重拳 (5A)", "probe_distances": [60, 56, 52, 48, 44, 68, 40, 36]},
    131: {"macro": "6A", "label": "前重攻击 (6A)", "probe_distances": [64, 56, 52, 48, 72, 44, 40]},
    132: {"macro": "2B", "label": "下轻拳 (2B)", "probe_distances": [60, 56, 52, 48, 44, 40]},
    134: {"macro": "2A", "label": "下重拳 (2A)", "probe_distances": [60, 56, 52, 48, 44, 40]},
    144: {"macro": "jump+B", "label": "跳轻攻击 (jB)", "probe_distances": [72, 64, 56, 80, 48]},
    149: {"macro": "jump+A", "label": "跳重攻击 (jA)", "probe_distances": [72, 64, 56, 80, 48]},
    184: {"macro": "walk_and_throw", "label": "投技 (Throw)", "probe_distances": [52, 48, 44]},
}


def _skill_macro(skill_key: str, sk: dict[str, Any]) -> str:
    mot = str(sk.get("cmd_motion", "236"))
    btn = str(sk.get("cmd_button", "B"))
    if btn in ("A/B", "A/B/C"):
        btn = "A" if mot == "236" else "B"
    if mot == "ab":
        core = "AB"
    elif mot == "mash":
        core = f"mash:{btn}"
    else:
        core = f"{mot}+{btn}"
    return f"jump+{core}" if skill_key == "air_barrage" else core


def _inspect_skill_ops(sk: dict[str, Any]) -> tuple[set[str], set[str]]:
    if str(sk.get("behavior") or "") != "custom_script":
        return set(), set()
    rules = ((sk.get("script") or {}).get("rules") or [])
    ops = {a.get("op") for r in rules if isinstance(r, dict) for a in (r.get("actions") or []) if isinstance(a, dict)}
    whens = {((r.get("when") or {}).get("type")) for r in rules if isinstance(r, dict)}
    return ops, whens


def compute_walk_approach_sequence(distance: int = 52, walk_speed: float = 2.0) -> list[dict[str, Any]]:
    """Adapt forward walk frames to fighter walk speed so walk-and-throw closes distance cleanly."""
    spd = max(0.8, min(4.5, float(walk_speed or 2.0)))
    # At dist=52 and walk_speed=2.0 -> 14f forward walk cleanly enters throw range (~24px)
    walk_frames = max(6, min(32, int(round((max(24, distance - 24) / spd)))))
    return [
        {"frames": 4, "buttons": []},
        {"frames": walk_frames, "buttons": ["Right"]},
        {"frames": 3, "buttons": ["Right", "A"]},
    ]


def _extract_move_intent_expectations(
    aid: int,
    acceptance_intent: dict[str, Any] | None,
    *,
    default_preserve_damage: bool = True,
    is_historical_preserved: bool = False,
) -> dict[str, Any]:
    """Derive explicit per-move acceptance rules ONLY from player-confirmed `acceptance_intent` (B02 + R5).

    NEVER infers authorization from existing project diffs; defaults safely to `preserve_damage=True`
    when `acceptance_intent` is omitted or does not target `aid`.
    """
    out: dict[str, Any] = {
        "has_confirmed_intent": False,
        "is_historical_preserved": bool(is_historical_preserved),
        "target_anim_id": None,
        "target_aspects": [],
        "protected_aspects": [],
        "protected_fields": [],
        "strict_field_whitelist": False,
        "preserve_damage": bool(default_preserve_damage),
        "expected_damage_start": None,
        "expected_damage_target": None,
        "expected_damage_delta": None,
        "damage_direction": "",
        "damage_target_mode": "config_damage",
        "frames_unchanged": False,
        "total_frames_unchanged": False,
        "expected_frame_deltas": {},
        "expected_frame_targets": {},
        "expected_frame_directions": {},
        "explicit_numeric_intent": False,
        "numeric_parse_ok": True,
        "unverifiable_runtime_notes": [],
        "goal_text": "",
    }
    if is_historical_preserved:
        # Unchanged move from an earlier round: verify preservation relative to round-start baseline (delta == 0)!
        out["preserve_damage"] = True
        out["frames_unchanged"] = True
        return out
    if not isinstance(acceptance_intent, dict) or not acceptance_intent:
        return out
    t_aid_raw = acceptance_intent.get("target_anim_id")
    if t_aid_raw is not None and str(t_aid_raw).lstrip("-").isdigit() and int(t_aid_raw) != int(aid):
        # Confirmed intent is for a DIFFERENT animation — keep safe protection on this move!
        return out

    actions = acceptance_intent.get("actions") or []
    t_asps = [str(a).strip().lower() for a in (acceptance_intent.get("allowed_aspects") or acceptance_intent.get("target_aspects") or []) if str(a).strip()]
    p_asps = [str(a).strip().lower() for a in (acceptance_intent.get("protected_aspects") or []) if str(a).strip()]
    p_fields = [str(f).strip().lower() for f in (acceptance_intent.get("protected_fields") or []) if str(f).strip()]
    constraints = acceptance_intent.get("constraints") if isinstance(acceptance_intent.get("constraints"), dict) else {}
    strict_wl = bool(acceptance_intent.get("strict_field_whitelist") or constraints.get("strict_field_whitelist"))

    for act in actions:
        if isinstance(act, dict) and act.get("aspect"):
            a = str(act["aspect"]).strip().lower()
            if a not in t_asps:
                t_asps.append(a)

    dmg_act = next((a for a in actions if isinstance(a, dict) and str(a.get("aspect") or "").lower() == "damage"), None)
    exp_dmg_start = None
    exp_dmg_target = None
    exp_dmg_delta = None
    dmg_dir = ""
    exp_num_intent = bool(acceptance_intent.get("needs_numeric_clarification"))
    num_parse_ok = not bool(acceptance_intent.get("needs_numeric_clarification"))
    if dmg_act is not None:
        dmg_dir = str(dmg_act.get("direction") or "").strip().lower()
        if dmg_act.get("expected_start_value") is not None:
            exp_dmg_start = int(dmg_act["expected_start_value"])
        if dmg_act.get("target_value") is not None:
            exp_dmg_target = int(dmg_act["target_value"])
        if dmg_act.get("signed_delta") is not None:
            exp_dmg_delta = int(dmg_act["signed_delta"])
        elif dmg_act.get("amount") is not None:
            amt = abs(int(dmg_act["amount"]))
            exp_dmg_delta = -amt if dmg_dir == "decrease" else (amt if dmg_dir == "increase" else None)
        if dmg_act.get("explicit_numeric_intent"):
            exp_num_intent = True
            if not dmg_act.get("numeric_parse_ok", True):
                num_parse_ok = False
    elif acceptance_intent.get("expected_damage_delta") is not None:
        exp_dmg_delta = int(acceptance_intent["expected_damage_delta"])
        dmg_dir = "increase" if exp_dmg_delta > 0 else ("decrease" if exp_dmg_delta < 0 else "unchanged")
    if acceptance_intent.get("expected_damage_target") is not None and exp_dmg_target is None:
        exp_dmg_target = int(acceptance_intent["expected_damage_target"])

    if "damage" in t_asps or dmg_act is not None or exp_dmg_target is not None or (exp_dmg_delta is not None and exp_dmg_delta != 0):
        preserve_dmg = False
    elif "preserve_damage" in constraints:
        preserve_dmg = bool(constraints["preserve_damage"])
    elif "preserve_damage" in acceptance_intent:
        preserve_dmg = bool(acceptance_intent["preserve_damage"])
    else:
        preserve_dmg = bool(default_preserve_damage)

    frames_unch = bool(
        constraints.get("frames_unchanged")
        or ("frames" in p_asps)
        or (not any(a in ("startup", "active", "recovery") for a in t_asps) and ("damage" in t_asps or "hitbox" in t_asps) and bool(p_asps or strict_wl or constraints.get("frames_unchanged")))
    )
    if constraints.get("frames_unchanged") is False and ("frames" not in p_asps) and not (strict_wl and not any(a in ("startup", "active", "recovery") for a in t_asps)):
        frames_unch = False

    exp_frame_deltas: dict[str, int] = {}
    exp_frame_targets: dict[str, int] = {}
    exp_frame_dirs: dict[str, str] = {}
    for act in actions:
        if not isinstance(act, dict):
            continue
        asp = str(act.get("aspect") or "").lower()
        if asp in ("startup", "active", "recovery"):
            if act.get("explicit_numeric_intent") and not act.get("numeric_parse_ok", True):
                exp_num_intent = True
                num_parse_ok = False
            if act.get("target_value") is not None:
                exp_frame_targets[asp] = int(act["target_value"])
            d_raw = str(act.get("direction") or "").lower()
            if d_raw in ("increase", "decrease"):
                exp_frame_dirs[asp] = d_raw
            sd = act.get("signed_delta")
            if sd is None and act.get("amount") is not None:
                amt = abs(int(act["amount"]))
                sd = -amt if d_raw == "decrease" else (amt if d_raw == "increase" else None)
            if sd is not None:
                exp_frame_deltas[asp] = int(sd)

    dmg_mode = str(acceptance_intent.get("damage_target_mode") or "config_damage").strip().lower()
    if dmg_mode not in ("config_damage", "runtime_hp_drop"):
        dmg_mode = "config_damage"

    out.update({
        "has_confirmed_intent": True,
        "target_anim_id": int(t_aid_raw) if (t_aid_raw is not None and str(t_aid_raw).lstrip("-").isdigit()) else int(aid),
        "target_aspects": t_asps,
        "protected_aspects": p_asps,
        "protected_fields": p_fields,
        "strict_field_whitelist": strict_wl,
        "preserve_damage": preserve_dmg,
        "expected_damage_start": exp_dmg_start,
        "expected_damage_target": exp_dmg_target,
        "expected_damage_delta": exp_dmg_delta,
        "damage_direction": dmg_dir,
        "damage_target_mode": dmg_mode,
        "frames_unchanged": frames_unch,
        "total_frames_unchanged": bool(constraints.get("total_frames_unchanged", False)),
        "expected_frame_deltas": exp_frame_deltas,
        "expected_frame_targets": exp_frame_targets,
        "expected_frame_directions": exp_frame_dirs,
        "explicit_numeric_intent": exp_num_intent,
        "numeric_parse_ok": num_parse_ok,
        "unverifiable_runtime_notes": list(acceptance_intent.get("unverifiable_runtime_notes") or []),
        "goal_text": str(acceptance_intent.get("goal_text") or "").strip(),
    })
    return out


def plan_verification_scenarios(
    proj: dict[str, Any],
    *,
    scope: str | None = None,
    focus_anim_id: int | None = None,
    changed_anims: list[int] | None = None,
    historical_changed_anims: list[int] | None = None,
    required_target_anims: list[int] | None = None,
    include_negative_controls: bool = True,
    preserve_damage: bool = True,
    acceptance_intent: dict[str, Any] | None = None,
    move_config_diffs: dict[int, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Build a complete, ID-stable scenario plan covering modified moves, confirmed round targets, historical regressions, skills, and controls.

    Guarantees (R01 / R05 / R5 / R6):
      - ALWAYS covers the confirmed round target (`required_target_anims` / `acceptance_intent.target_anim_id`)
        even when the Agent made 0 edits (`changed_anims=[]`) or `focus_anim_id` was omitted (SDK default parity!).
      - Active round targets ALWAYS take precedence over `historical_changed_anims` (NEVER downgraded to `historical_preserved`).
      - Never silently falls back to `5A` for animations outside `ANIM_INPUT_MAP`.
    """
    is_vanilla = proj.get("project_kind") == "vanilla_mod" and proj.get("vanilla_slot") is not None
    smode = str(proj.get("vanilla_skill_mode") or "hybrid").lower() if is_vanilla else "replace"
    skills = normalize_skills_commands(proj.get("skills"))
    phys = proj.get("physics") or {}
    walk_speed = float(phys.get("walk_speed", 2.0))
    plan: list[dict[str, Any]] = []

    changed_list = sorted({int(a) for a in (changed_anims or []) if str(a).lstrip("-").isdigit()})
    req_target_set: set[int] = {int(a) for a in (required_target_anims or []) if str(a).lstrip("-").isdigit()}
    if isinstance(acceptance_intent, dict) and acceptance_intent.get("confirmed_by_player", True):
        t_raw = acceptance_intent.get("target_anim_id")
        if t_raw is not None and str(t_raw).lstrip("-").isdigit():
            req_target_set.add(int(t_raw))
        auth_raw_p = acceptance_intent.get("authorized_anim_ids")
        if isinstance(auth_raw_p, list):
            for x in auth_raw_p:
                if x is not None and str(x).lstrip("-").isdigit():
                    req_target_set.add(int(x))
    hist_set = {
        int(a)
        for a in (historical_changed_anims or [])
        if str(a).lstrip("-").isdigit() and int(a) not in req_target_set
    }
    is_focused_partial = (scope == "focused_partial") and (focus_anim_id is not None)

    target_anims: list[int] = []
    if is_focused_partial:
        target_anims = [int(focus_anim_id)]
    else:
        for a in sorted(req_target_set):
            if a not in target_anims:
                target_anims.append(a)
        for a in changed_list:
            if a not in target_anims:
                target_anims.append(a)
        for a in sorted(hist_set):
            if a not in target_anims:
                target_anims.append(a)
        if focus_anim_id is not None and int(focus_anim_id) not in target_anims:
            target_anims.append(int(focus_anim_id))

    # 0. Confirmed target, modified, historical-regression, or focused animation tuning checks
    for aid in target_anims:
        is_hist = (aid in hist_set) and (aid not in set(changed_list)) and (aid not in req_target_set)
        case_cat = "historical_preserved" if is_hist else "modified_target"
        spec = ANIM_INPUT_MAP.get(aid)
        if spec is None:
            plan.append({
                "case_id": f"tune_anim_{aid}_unmapped",
                "name": f"tune_anim_{aid}_unmapped",
                "kind": "unmapped_manual_required",
                "category": case_cat,
                "skill_name": f"动作 #{aid} 未映射招式（需手动实机验证）",
                "expected_anim": aid,
                "p1_input": None,
                "observe_frames": 0,
                "required": True,
                "unmapped_reason": f"动作 #{aid} 尚无可靠自动输入映射，不能用 5A 替代，需手动实机验证",
            })
            continue
        macro = str(spec["macro"])
        lbl = str(spec["label"])
        probes = list(spec.get("probe_distances") or [60, 56, 52, 48, 44])
        if macro == "walk_and_throw":
            plan.append({
                "case_id": f"tune_anim_{aid}_throw",
                "name": f"tune_anim_{aid}_throw",
                "kind": "walk_and_throw",
                "category": case_cat,
                "skill_name": f"{'历史修改回归' if is_hist else '目标招式'} #{aid} ({lbl}) 走近投技实机验证",
                "expected_anim": aid,
                "expected_anims": [5, 184],
                "distance": probes[0],
                "p1_hp": 223,
                "p1_sp": 223,
                "p2_hp": 223,
                "p2_sp": 223,
                "p1_input_sequence": compute_walk_approach_sequence(distance=probes[0], walk_speed=walk_speed),
                "p1_input": "wait:4;walk_to_throw:6A",
                "observe_frames": 80,
                "required": True,
            })
            continue

        mv_exp = _extract_move_intent_expectations(
            aid,
            acceptance_intent,
            default_preserve_damage=preserve_damage,
            is_historical_preserved=is_hist,
        )
        cfg_diff = (move_config_diffs or {}).get(aid) or {}
        prefix_lbl = "历史修改保留回归" if is_hist else "目标招式"
        plan.append({
            "case_id": f"tune_anim_{aid}_whiff",
            "name": f"tune_anim_{aid}_whiff",
            "kind": "move_whiff_timing",
            "category": case_cat,
            "skill_name": f"{prefix_lbl} #{aid} ({lbl}) 挥空收招节奏验证",
            "expected_anim": aid,
            "distance": 160,
            "p1_hp": 223,
            "p1_sp": 223,
            "p2_hp": 223,
            "p2_sp": 223,
            "p1_input": macro,
            "hold_back_after_p1": False,
            "observe_frames": 85,
            "expected_spec": mv_exp,
            "config_diff": cfg_diff,
            "required": True,
        })
        plan.append({
            "case_id": f"tune_anim_{aid}_hit",
            "name": f"tune_anim_{aid}_hit",
            "kind": "move_hit_damage",
            "category": case_cat,
            "skill_name": f"{prefix_lbl} #{aid} ({lbl}) 校准命中与伤害验证",
            "expected_anim": aid,
            "distance": probes[0],
            "probe_distances": probes,
            "calibrate_hit_distance": True,
            "preserve_damage": bool(mv_exp["preserve_damage"]),
            "expected_spec": mv_exp,
            "config_diff": cfg_diff,
            "p1_hp": 223,
            "p1_sp": 223,
            "p2_hp": 223,
            "p2_sp": 223,
            "p1_input": macro,
            "hold_back_after_p1": False,
            "observe_frames": 75,
            "required": True,
        })

    if is_focused_partial:
        return plan

    # 1. Enabled custom / Skill-Forge slots with full multi-branch expansion!
    if (not is_vanilla) or smode != "vanilla":
        for idx_s, k in enumerate(SKILL_ORDER):
            sk = skills.get(k) or {}
            if not sk.get("enabled", True):
                continue
            beh = str(sk.get("behavior") or "")
            ops, whens = _inspect_skill_ops(sk)
            is_sup = bool(sk.get("require_low_hp")) or (k == "super_storm")
            req_abs = bool(sk.get("require_absorbed_dragon")) or ("nine_dragons_barrage" in ops)
            is_reflect = "reflect_projectiles" in ops
            is_counter = ("counter_strike" in ops) or ("on_got_hit" in whens)
            is_detonate = "detonate_stakes" in ops
            is_air = k == "air_barrage"
            macro = _skill_macro(k, sk)
            tag_hex = f"0x{(0x80 | idx_s) if (is_vanilla and smode == 'hybrid') else (idx_s + 1):02X}"
            sname = str(sk.get("name") or k)
            exp_anim = int(sk.get("anim_id") or 0)

            # Special Case A: Conditional Phase-2 Super (e.g., Hiei Nine Dragons — 3 branches!)
            if req_abs:
                plan.append({
                    "case_id": f"skill_{k}_unabsorbed_baseline",
                    "name": f"skill_{k}_unabsorbed_baseline",
                    "kind": "conditional_phase2_unabsorbed",
                    "skill_key": k,
                    "skill_name": f"{sname} · 未附体常态对照",
                    "expected_custom_tag": tag_hex,
                    "distance": 115,
                    "p1_hp": 80,
                    "p1_sp": 223,
                    "p2_hp": 223,
                    "p2_sp": 223,
                    "p1_input": macro,
                    "observe_frames": 110,
                    "required": True,
                })
                plan.append({
                    "case_id": f"skill_{k}_phase2_cast",
                    "name": f"skill_{k}_phase2_cast",
                    "kind": "conditional_phase2_super",
                    "skill_key": k,
                    "skill_name": f"{sname} · 已附体低/零灵力释放",
                    "prerequisite": "hiei_absorbed_dragon_sub12",
                    "expected_anim": exp_anim,
                    "expected_custom_tag": tag_hex,
                    "distance": 115,
                    "p1_hp": 80,
                    "p1_sp": 0,
                    "p2_hp": 223,
                    "p2_sp": 223,
                    "p1_input": macro,
                    "observe_frames": 160,
                    "required": True,
                })
                plan.append({
                    "case_id": f"skill_{k}_post_consume_reinput",
                    "name": f"skill_{k}_post_consume_reinput",
                    "kind": "conditional_phase2_consumed",
                    "skill_key": k,
                    "skill_name": f"{sname} · 释放后状态消耗不可立即重复",
                    "prerequisite": "hiei_absorbed_dragon_sub12",
                    "expected_custom_tag": tag_hex,
                    "distance": 115,
                    "p1_hp": 80,
                    "p1_sp": 0,
                    "p2_hp": 223,
                    "p2_sp": 223,
                    "p1_input": f"{macro};wait:90;{macro}",
                    "observe_frames": 180,
                    "required": True,
                })
                continue

            # Special Case B: Dual Reflect + Melee Counter Stance (e.g., Genkai Spirit Mirror / Jinrai Parry — 3 branches!)
            if is_reflect and is_counter:
                plan.append({
                    "case_id": f"skill_{k}_reflect",
                    "name": f"skill_{k}_reflect",
                    "kind": "reflect_projectile",
                    "skill_key": k,
                    "skill_name": f"{sname} · 反射投射物",
                    "expected_anim": exp_anim,
                    "expected_custom_tag": tag_hex,
                    "distance": 195,
                    "p1_hp": 223,
                    "p1_sp": 223,
                    "p2_hp": 223,
                    "p2_sp": 223,
                    "p1_input": macro,
                    "p2_input": "236+A_hold14",
                    "p1_trigger_on_p2_proj_dist": 120,
                    "observe_frames": 135,
                    "required": True,
                })
                plan.append({
                    "case_id": f"skill_{k}_melee_counter",
                    "name": f"skill_{k}_melee_counter",
                    "kind": "melee_counter",
                    "skill_key": k,
                    "skill_name": f"{sname} · 近身反击",
                    "expected_anim": exp_anim,
                    "expected_custom_tag": tag_hex,
                    "distance": 62,
                    "p1_hp": 223,
                    "p1_sp": 223,
                    "p2_hp": 223,
                    "p2_sp": 223,
                    "p1_input": macro,
                    "p2_input": "wait:4;5A",
                    "observe_frames": 110,
                    "required": True,
                })
                if include_negative_controls:
                    plan.append({
                        "case_id": f"skill_{k}_whiff_control",
                        "name": f"skill_{k}_whiff_control",
                        "kind": "counter_whiff_control",
                        "skill_key": k,
                        "skill_name": f"{sname} · 空放/过窗对照",
                        "expected_anim": exp_anim,
                        "expected_custom_tag": tag_hex,
                        "distance": 150,
                        "p1_hp": 223,
                        "p1_sp": 223,
                        "p2_hp": 223,
                        "p2_sp": 223,
                        "p1_input": macro,
                        "observe_frames": 85,
                        "required": True,
                    })
                continue

            # Special Case C: Setup + Detonate chain (separated from empty-field cast!)
            if is_detonate:
                setup_key = next(
                    (sk2 for sk2 in SKILL_ORDER if sk2 != k and (skills.get(sk2) or {}).get("enabled", True) and "spawn_projectile" in _inspect_skill_ops(skills[sk2])[0]),
                    None,
                )
                if setup_key:
                    setup_macro = _skill_macro(setup_key, skills[setup_key])
                    plan.append({
                        "case_id": f"skill_{k}_chain_detonate",
                        "name": f"skill_{k}_chain_detonate",
                        "kind": "setup_and_detonate",
                        "skill_key": k,
                        "skill_name": f"{sname} · 设物后连锁引爆",
                        "expected_anim": exp_anim,
                        "expected_custom_tag": tag_hex,
                        "distance": 135,
                        "p1_hp": 223,
                        "p1_sp": 223,
                        "p2_hp": 223,
                        "p2_sp": 223,
                        "p1_input": f"{setup_macro};wait:28;{macro}",
                        "observe_frames": 120,
                        "required": True,
                    })
                if include_negative_controls:
                    plan.append({
                        "case_id": f"skill_{k}_empty_cast",
                        "name": f"skill_{k}_empty_cast",
                        "kind": "detonate_empty_control",
                        "skill_key": k,
                        "skill_name": f"{sname} · 无物空放对照",
                        "expected_anim": exp_anim,
                        "expected_custom_tag": tag_hex,
                        "distance": 135,
                        "p1_hp": 223,
                        "p1_sp": 223,
                        "p2_hp": 223,
                        "p2_sp": 223,
                        "p1_input": macro,
                        "observe_frames": 90,
                        "required": True,
                    })
                continue

            # Standard single-branch special move
            if is_counter:
                dist = 64
                kind = "melee_counter"
            elif is_reflect:
                dist = 195
                kind = "reflect_projectile"
            elif beh in ("projectile_beam", "sky_pillar"):
                dist = 155
                kind = "skill_trigger"
            elif is_air:
                dist = 110
                kind = "skill_trigger"
            elif is_sup:
                dist = 115
                kind = "skill_trigger"
            else:
                dist = 95
                kind = "skill_trigger"

            sc: dict[str, Any] = {
                "case_id": f"skill_{k}",
                "name": f"skill_{k}",
                "kind": kind,
                "skill_key": k,
                "skill_name": sname,
                "expected_anim": exp_anim,
                "expected_custom_tag": tag_hex,
                "distance": dist,
                "p1_hp": 80 if is_sup else 223,
                "p1_sp": 223,
                "p2_hp": 223,
                "p2_sp": 223,
                "p1_input": macro,
                "observe_frames": 135 if (is_reflect or is_sup) else 100,
                "required": True,
            }
            if is_reflect:
                sc["p2_input"] = "236+A_hold14"
                sc["p1_trigger_on_p2_proj_dist"] = 120
            elif is_counter:
                sc["p2_input"] = "wait:4;5A"
            plan.append(sc)

    # 2. Core normals + genuine walk-and-throw for original fighters, OR preserved native move(s) for vanilla mods
    if not is_vanilla:
        plan.append({
            "case_id": "core_normals_5b_5a",
            "name": "core_normals_5b_5a",
            "kind": "normal_chain",
            "skill_name": "基础普攻连段 (5B → 5A)",
            "expected_anims": [128, 130],
            "distance": 60,
            "p1_hp": 223,
            "p1_sp": 223,
            "p2_hp": 223,
            "p2_sp": 223,
            "p1_input": "5B;wait:16;5A",
            "observe_frames": 75,
            "required": True,
        })
        walk_seq = compute_walk_approach_sequence(distance=52, walk_speed=walk_speed)
        plan.append({
            "case_id": "core_walk_and_throw",
            "name": "core_walk_and_throw",
            "kind": "walk_and_throw",
            "skill_name": "走近投技 (#5 行走 → #184 投技)",
            "expected_anims": [5, 184],
            "distance": 52,
            "p1_hp": 223,
            "p1_sp": 223,
            "p2_hp": 223,
            "p2_sp": 223,
            "p1_input_sequence": walk_seq,
            "p1_input": "wait:4;walk_to_throw:6A",
            "observe_frames": 80,
            "required": True,
        })
    else:
        vslot = int(proj["vanilla_slot"])
        # For pure vanilla tuning, test edited animations + one untouched native special
        overridden_mots = {
            (skills[k]["cmd_motion"], skills[k]["cmd_button"])
            for k in SKILL_ORDER
            if smode != "vanilla" and k != "air_barrage" and skills[k].get("enabled", True)
        }
        for mv in NATIVE_MOVE_SPECS.get(vslot, []):
            if mv.get("is_air"):
                continue
            ov_m, ov_b = _infer_native_override_cmd(mv.get("input", ""), False)
            if not ov_m:
                continue
            # Match by BOTH motion AND button (never deduplicate different buttons on same motion!)
            pick_btn = "B" if ov_b in ("A/B", "A/B/C", "B") else (ov_b or "B")
            if any(om == ov_m and (ob in (pick_btn, "A/B", "A/B/C")) for om, ob in overridden_mots):
                continue
            is_sup = bool(mv.get("is_super"))
            macro = "AB" if ov_m == "ab" else (f"mash:{pick_btn}" if ov_m == "mash" else f"{ov_m}+{pick_btn}")
            var_anims = [int(v["anim_id"]) for v in (mv.get("variants") or []) if v.get("anim_id")]
            plan.append({
                "case_id": f"native_{mv['id']}",
                "name": f"native_{mv['id']}",
                "kind": "native_preserved",
                "category": "preserved_control",
                "skill_name": f"保留原版招式 · {mv['name']}",
                "expected_anims_any": var_anims,
                "distance": 150,
                "p1_hp": 80 if is_sup else 223,
                "p1_sp": 223,
                "p2_hp": 223,
                "p2_sp": 223,
                "p1_input": macro,
                "observe_frames": 85,
                "required": True,
            })
            break

    if not plan:
        plan.append({
            "case_id": "core_5a_probe",
            "name": "core_5a_probe",
            "kind": "normal_chain",
            "skill_name": "基础重拳 (#130)",
            "expected_anims": [130],
            "distance": 62,
            "p1_hp": 223,
            "p1_sp": 223,
            "p2_hp": 223,
            "p2_sp": 223,
            "p1_input": "5A",
            "observe_frames": 70,
            "required": True,
        })

    return plan


def evaluate_scenario_trace(
    scenario: dict[str, Any],
    trace: dict[str, Any],
    *,
    baseline_trace: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Semantically evaluate ONE collected trace against its scenario's exact preconditions and goals."""
    cid = str(scenario.get("case_id") or scenario.get("name") or trace.get("name") or "case")
    kind = str(scenario.get("kind") or "skill_trigger")
    crashed = bool(trace.get("crashed"))

    anims_seen = [int(x) for x in (trace.get("p1_anims_seen") or [])]
    anims_set = set(anims_seen)
    states_seen = {str(x) for x in (trace.get("p1_states_seen") or [])}
    p2_states = {str(x) for x in (trace.get("p2_states_seen") or [])}
    tags_seen = {str(x).upper() for x in (trace.get("p1_custom_tags_seen") or [])}
    dmg = int(trace.get("p2_damage_dealt", 0))
    p2_hit_drops = int(trace.get("p2_hit_drops", 0))
    subs = int(trace.get("peak_p1_sub_objs", 0))
    z80 = int(trace.get("z80_voice_frames", 0))
    hp_gain = int(trace.get("p1_hp_end", 0)) - int(trace.get("p1_hp_start", 0))
    sp_spent = int(trace.get("p1_sp_start", 0)) - int(trace.get("p1_sp_min", 0))
    sp_gain = int(trace.get("p1_sp_max", 0)) - int(trace.get("p1_sp_start", 0))
    refl = bool(trace.get("reflected_detected"))
    p1_dmg_taken = int(trace.get("p1_hp_start", 0)) - int(trace.get("p1_hp_min", 0))

    base_out: dict[str, Any] = {
        "case_id": cid,
        "scenario": scenario.get("name") or cid,
        "kind": kind,
        "anim_id": (int(scenario["expected_anim"]) if scenario.get("expected_anim") is not None else None),
        "expected_anim": (int(scenario["expected_anim"]) if scenario.get("expected_anim") is not None else None),
        "backend_conditions": trace.get("backend_conditions"),
        "category": scenario.get("category") or ("preserved_control" if kind == "native_preserved" else "modified_target"),
        "skill_name": scenario.get("skill_name") or scenario.get("name") or cid,
        "input": trace.get("p1_input") or scenario.get("p1_input"),
        "crashed": crashed,
        "p2_damage": dmg,
        "p2_hit_drops": p2_hit_drops,
        "p2_states_seen": sorted(p2_states),
        "peak_sub_objs": subs,
        "sp_spent": sp_spent,
        "hp_gain": hp_gain,
        "reflected": refl,
        "z80_voice_frames": z80,
        "p1_anims_seen": anims_seen,
        "p1_states_seen": sorted(states_seen),
        "p1_custom_tags_seen": sorted(tags_seen),
        "move_started_frame": trace.get("move_started_frame"),
        "obs_frames_completed": trace.get("obs_frames_completed"),
        "screenshots": trace.get("screenshots") or [],
    }

    if kind == "unmapped_manual_required":
        exp_a = scenario.get("expected_anim")
        reason = str(
            scenario.get("unmapped_reason")
            or f"动作 #{exp_a} 尚无可靠自动输入映射，需手动实机验证"
        )
        return {
            **base_out,
            "status": "not_run",
            "passed": False,
            "triggered": False,
            "precondition_met": False,
            "expected_anim": exp_a,
            "reason": reason,
            "player_summary": f"动作 #{exp_a} 暂时无法自动出招验证，请进练习场手动试玩",
        }

    if crashed:
        return {
            **base_out,
            "status": "fail",
            "passed": False,
            "triggered": False,
            "precondition_met": True,
            "reason": f"68000 异常崩溃 @ {trace.get('crash_pc', 'unknown')}",
        }

    # --- 1. Walk & Throw (RUN01 / RUN02) ---
    if kind == "walk_and_throw":
        has_walk = 5 in anims_set
        has_throw = 184 in anims_set
        p2_reacted = (dmg > 0) or bool(p2_states & _P2_REACTION_STATES)
        missing_parts = []
        if not has_walk:
            missing_parts.append("行走 #5")
        if not has_throw:
            missing_parts.append("投技 #184")
        if not p2_reacted:
            missing_parts.append("对手受投反应")
        if not missing_parts:
            return {
                **base_out,
                "status": "pass",
                "passed": True,
                "triggered": True,
                "precondition_met": True,
                "reason": f"已观察到行走 #5、投技 #184 及对手反应（伤害 {dmg}）",
            }
        seen_str = ", ".join(f"#{a}" for a in anims_seen) if anims_seen else "无动作"
        return {
            **base_out,
            "status": "fail",
            "passed": False,
            "triggered": False,
            "precondition_met": has_walk,
            "reason": f"未观察到{'与'.join(missing_parts)}，本次出现 {seen_str}。请缩短起始距离或调整走近帧数后重测",
        }

    # --- 2. Conditional Phase-2 Super (RUN03 / RUN04: e.g. Hiei Nine Dragons) ---
    if kind == "conditional_phase2_super":
        pre_active = bool(trace.get("phase2_sub12_active_before"))
        exp_tag = str(scenario.get("expected_custom_tag") or "").upper()
        tag_hit = (exp_tag in tags_seen) if exp_tag else bool(tags_seen)
        dragons_spawned = int(trace.get("nine_dragons_spawned", trace.get("dynamic_pool_peak", 0)))
        phase2_consumed = bool(trace.get("phase2_sub12_consumed", False))

        if not pre_active and not tag_hit and dragons_spawned <= 1:
            return {
                **base_out,
                "status": "inconclusive",
                "passed": False,
                "triggered": False,
                "precondition_met": False,
                "reason": (
                    "前置条件未满足：测试中未观察到黑龙附体第二形态 (SUB_12)，且无自定义技能标签或九龙生成序列。"
                    "本次若仅触发普通黑龙波，只可记作常态保留项，不能证明附体新招成立，也不代表该作品存在缺陷。"
                ),
            }
        # Precondition met: verify unique Phase-2 outcome!
        unique_ok = tag_hit or dragons_spawned >= 3 or (pre_active and sp_spent == 0 and dmg > 0)
        if pre_active and unique_ok:
            return {
                **base_out,
                "status": "pass",
                "passed": True,
                "triggered": True,
                "precondition_met": True,
                "reason": f"附体前提已建立，触发自定义新招（tag={sorted(tags_seen)}, 生成数={dragons_spawned}, 消耗附体={phase2_consumed}, 伤害={dmg}）",
            }
        return {
            **base_out,
            "status": "fail",
            "passed": False,
            "triggered": False,
            "precondition_met": pre_active,
            "reason": f"已建立附体前提={pre_active}，但未观测到预期附体新招事件（tag={sorted(tags_seen)}, 生成数={dragons_spawned}）",
        }

    if kind == "conditional_phase2_unabsorbed":
        exp_tag = str(scenario.get("expected_custom_tag") or "").upper()
        # Unabsorbed MUST NOT trigger the Phase-2 custom override tag!
        if exp_tag and exp_tag in tags_seen:
            return {
                **base_out,
                "status": "fail",
                "passed": False,
                "triggered": True,
                "precondition_met": True,
                "reason": f"未附体状态下意外触发了附体限定标签 {exp_tag}",
            }
        normal_ok = sp_spent > 0 or dmg > 0 or subs > 0
        return {
            **base_out,
            "status": "pass" if normal_ok else "inconclusive",
            "passed": normal_ok,
            "triggered": normal_ok,
            "precondition_met": True,
            "reason": "未附体状态下正确保留原版招式且未误触发附体限定技" if normal_ok else "未附体对照组未观察到原版招式释放",
        }

    if kind == "conditional_phase2_consumed":
        second_triggered = bool(trace.get("second_cast_custom_triggered", False))
        consumed = bool(trace.get("phase2_sub12_consumed", False))
        if trace.get("phase2_sub12_active_before") is False:
            return {
                **base_out,
                "status": "inconclusive",
                "passed": False,
                "triggered": False,
                "precondition_met": False,
                "reason": "前置附体状态未建立，无法验证释放后的状态消耗",
            }
        ok = consumed and not second_triggered
        return {
            **base_out,
            "status": "pass" if ok else "fail",
            "passed": ok,
            "triggered": consumed,
            "precondition_met": True,
            "reason": "释放后附体状态已消耗，再次输入无法立即重复释放" if ok else f"状态消耗检查未通过 (consumed={consumed}, second_triggered={second_triggered})",
        }

    # --- 3. Reflect & Melee Counter Branches (RUN05) ---
    if kind == "reflect_projectile":
        if refl:
            return {
                **base_out,
                "status": "pass",
                "passed": True,
                "triggered": True,
                "precondition_met": True,
                "reason": f"已观测到敌方飞行道具反转归属与方向（SP变化={sp_gain:+d}, 反击伤害={dmg}）",
            }
        p2_fired = bool(trace.get("p2_projectile_seen", True))
        return {
            **base_out,
            "status": "fail" if p2_fired else "inconclusive",
            "passed": False,
            "triggered": False,
            "precondition_met": p2_fired,
            "reason": "未观测到敌方飞行道具被成功反弹" if p2_fired else "对手未发出飞行道具，反射前提未满足",
        }

    if kind == "melee_counter":
        exp_anim = int(scenario.get("expected_anim") or 0)
        in_stance = (exp_anim in anims_set if exp_anim else False) or bool(tags_seen)
        countered = in_stance and (p1_dmg_taken == 0) and (dmg > 0 or sp_gain > 0 or bool(trace.get("counter_triggered")))
        if countered:
            return {
                **base_out,
                "status": "pass",
                "passed": True,
                "triggered": True,
                "precondition_met": True,
                "reason": f"近身当身成立：零受伤触发反击（伤害={dmg}, SP返还={sp_gain}）",
            }
        return {
            **base_out,
            "status": "fail",
            "passed": False,
            "triggered": in_stance,
            "precondition_met": True,
            "reason": f"近身反击分支未通过（进架势={in_stance}, 自身损血={p1_dmg_taken}, 反击伤害={dmg}）",
        }

    if kind == "counter_whiff_control":
        exp_anim = int(scenario.get("expected_anim") or 0)
        in_stance = (exp_anim in anims_set if exp_anim else False) or bool(tags_seen)
        false_fire = refl or dmg > 0
        ok = in_stance and not false_fire
        return {
            **base_out,
            "status": "pass" if ok else "fail",
            "passed": ok,
            "triggered": in_stance,
            "precondition_met": True,
            "reason": "空放/过窗对照正常：进入架势且未误触发反击或反射" if ok else f"空放对照异常（进架势={in_stance}, 误反射={refl}, 误伤害={dmg}）",
        }

    # --- 4. Setup & Detonate ---
    if kind == "setup_and_detonate":
        setup_ok = subs > 0 or bool(trace.get("setup_object_seen"))
        detonated = bool(trace.get("detonation_detected")) or (setup_ok and dmg > 0)
        ok = setup_ok and detonated
        return {
            **base_out,
            "status": "pass" if ok else ("fail" if setup_ok else "inconclusive"),
            "passed": ok,
            "triggered": detonated,
            "precondition_met": setup_ok,
            "reason": f"已观测到设置物出场并连锁引爆（伤害={dmg}, 峰值子物体={subs}）" if ok else f"设物/引爆链未完整成立 (setup={setup_ok}, detonated={detonated})",
        }

    if kind == "detonate_empty_control":
        exp_anim = int(scenario.get("expected_anim") or 0)
        entered = (exp_anim in anims_set if exp_anim else False) or bool(tags_seen)
        false_chain = bool(trace.get("detonation_detected"))
        ok = entered and not false_chain
        return {
            **base_out,
            "status": "pass" if ok else "fail",
            "passed": ok,
            "triggered": entered,
            "precondition_met": True,
            "reason": "无物空放对照正常（未误判为连锁引爆）" if ok else "无物空放被误触发连锁引爆或未进入动作",
        }

    # --- 5. Honest Move Whiff Timing & Calibrated Hit/Damage Verification (R02 / R03 / R04) ---
    effective_kind = kind
    if kind == "vanilla_frame_tuning":
        sc_name_low = str(scenario.get("name") or cid).lower()
        sc_dist = int(trace.get("distance", scenario.get("distance", 160)) or 160)
        if sc_name_low.endswith("_hit") or ("hit" in sc_name_low and "whiff" not in sc_name_low) or sc_dist <= 80:
            effective_kind = "move_hit_damage"
        else:
            effective_kind = "move_whiff_timing"

    if effective_kind == "move_hit_damage":
        exp_anim = int(scenario.get("expected_anim") or 0)
        hit_anim = (exp_anim in anims_set) if exp_anim else bool(anims_set)
        cand_anim_frames = int((trace.get("p1_anim_frame_counts") or {}).get(str(exp_anim), 0))
        hit_states_seen = sorted(p2_states & _P2_HIT_REACTION_STATES)
        guard_states_seen = sorted(p2_states & _P2_GUARD_STATES)
        hit_confirmed = bool(hit_anim and (p2_hit_drops > 0) and (dmg > 0) and bool(hit_states_seen))
        used_dist = int(trace.get("calibrated_distance") or trace.get("distance") or scenario.get("distance") or 0)
        preserve_damage = bool(scenario.get("preserve_damage", True))

        extra_hit: dict[str, Any] = {
            "anim_id": exp_anim,
            "expected_anim": exp_anim,
            "anim_active_ticks": cand_anim_frames,
            "distance": used_dist,
            "calibrated_distance": used_dist,
            "probe_history": trace.get("probe_history"),
            "hit_confirmed": hit_confirmed,
            "p2_hit_states_seen": hit_states_seen,
            "p2_guard_states_seen": guard_states_seen,
            "candidate_damage": dmg,
            "baseline_damage": None,
            "damage_delta": None,
            "baseline_hit_confirmed": None,
        }

        base_hit_confirmed = None
        base_dmg = None
        if baseline_trace is not None:
            b_anims = {int(x) for x in (baseline_trace.get("p1_anims_seen") or [])}
            b_p2_states = {str(x) for x in (baseline_trace.get("p2_states_seen") or [])}
            b_dmg = int(baseline_trace.get("p2_damage_dealt", 0))
            b_drops = int(baseline_trace.get("p2_hit_drops", 0))
            b_anim_ok = (exp_anim in b_anims) if exp_anim else bool(b_anims)
            base_hit_confirmed = bool(b_anim_ok and (b_drops > 0) and (b_dmg > 0) and bool(b_p2_states & _P2_HIT_REACTION_STATES))
            base_dmg = b_dmg
            extra_hit["baseline_damage"] = base_dmg
            extra_hit["baseline_hit_confirmed"] = base_hit_confirmed
            extra_hit["baseline_anim_ticks"] = int((baseline_trace.get("p1_anim_frame_counts") or {}).get(str(exp_anim), 0))
            if hit_confirmed and base_hit_confirmed:
                extra_hit["damage_delta"] = dmg - base_dmg

        if not hit_anim:
            return {
                **base_out,
                **extra_hit,
                "status": "fail",
                "passed": False,
                "triggered": False,
                "precondition_met": True,
                "reason": f"未观察到目标动作 #{exp_anim} 出招（实际出现 {anims_seen}）",
                "player_summary": f"动作 #{exp_anim} 未成功出招，无法验证命中与伤害",
            }

        if baseline_trace is not None:
            if (not base_hit_confirmed) and (not hit_confirmed):
                return {
                    **base_out,
                    **extra_hit,
                    "status": "inconclusive",
                    "passed": False,
                    "triggered": True,
                    "precondition_met": False,
                    "reason": (
                        f"原版基准与当前版本在距离 {used_dist}px 下均未打中对手"
                        f"（p2_hit_drops={p2_hit_drops}, p2_damage={dmg}, p2_states={sorted(p2_states)}），无法验证命中伤害"
                    ),
                    "player_summary": "目标招式已出招，但基线与当前版本在这个距离下都没打中对手，伤害尚未验证",
                }
            if base_hit_confirmed and (not hit_confirmed):
                return {
                    **base_out,
                    **extra_hit,
                    "status": "fail",
                    "passed": False,
                    "triggered": True,
                    "precondition_met": True,
                    "reason": (
                        f"命中退化：原版基准在距离 {used_dist}px 下可稳定命中（伤害 {base_dmg}），"
                        f"当前版本未命中（p2_hit_drops={p2_hit_drops}, p2_damage={dmg}, p2_states={sorted(p2_states)}）"
                    ),
                    "player_summary": f"原版在 {used_dist}px 能打中（伤害 {base_dmg}），但修改后没打中对手",
                }
            if hit_confirmed and base_hit_confirmed:
                d_delta = dmg - int(base_dmg or 0)
                exp_spec = scenario.get("expected_spec") if isinstance(scenario.get("expected_spec"), dict) else {}
                cfg_diff = scenario.get("config_diff") if isinstance(scenario.get("config_diff"), dict) else {}
                cfg_dmg_base = cfg_diff.get("baseline_damage")
                cfg_dmg_cand = cfg_diff.get("current_damage")
                cfg_dmg_delta = (
                    (int(cfg_dmg_cand) - int(cfg_dmg_base))
                    if (cfg_dmg_base is not None and cfg_dmg_cand is not None)
                    else None
                )
                cfg_frame_deltas = cfg_diff.get("frame_deltas") if isinstance(cfg_diff.get("frame_deltas"), dict) else {}
                cfg_van_dmg = cfg_diff.get("vanilla_damage")
                cfg_van_delta = cfg_diff.get("vanilla_damage_delta")
                base_lbl_txt = str(cfg_diff.get("baseline_label") or "本轮起点")
                field_viols = list(cfg_diff.get("field_violations") or [])
                unver_notes = list(exp_spec.get("unverifiable_runtime_notes") or [])

                cand_hit_abs = trace.get("hit_frame_abs")
                base_hit_abs = baseline_trace.get("hit_frame_abs")
                hit_shift = (
                    (int(cand_hit_abs) - int(base_hit_abs))
                    if (cand_hit_abs is not None and base_hit_abs is not None)
                    else 0
                )
                aligned_ctrl = trace.get("timing_aligned_control") if isinstance(trace.get("timing_aligned_control"), dict) else None
                hit_timing_aligned = bool(
                    (hit_shift == 0 and cand_hit_abs is not None and base_hit_abs is not None)
                    or (aligned_ctrl and aligned_ctrl.get("hit_timing_aligned"))
                )
                eff_rt_delta = (
                    int(aligned_ctrl["aligned_damage_delta"])
                    if (aligned_ctrl and aligned_ctrl.get("hit_timing_aligned") and aligned_ctrl.get("aligned_damage_delta") is not None)
                    else d_delta
                )
                eff_rt_cand = (
                    int(aligned_ctrl["aligned_candidate_damage"])
                    if (aligned_ctrl and aligned_ctrl.get("hit_timing_aligned") and aligned_ctrl.get("aligned_candidate_damage") is not None)
                    else dmg
                )

                extra_hit.update({
                    "expected_spec": exp_spec,
                    "baseline_label": base_lbl_txt,
                    "config_damage_baseline": cfg_dmg_base,
                    "config_damage_candidate": cfg_dmg_cand,
                    "config_damage_delta": cfg_dmg_delta,
                    "config_damage_diff": (
                        {"baseline": cfg_dmg_base, "current": cfg_dmg_cand, "delta": cfg_dmg_delta, "vanilla": cfg_van_dmg, "vanilla_delta": cfg_van_delta}
                        if (cfg_dmg_base is not None and cfg_dmg_cand is not None)
                        else None
                    ),
                    "vanilla_config_damage": cfg_van_dmg,
                    "vanilla_config_damage_delta": cfg_van_delta,
                    "config_frame_deltas": cfg_frame_deltas,
                    "field_violations": field_viols,
                    "unverifiable_runtime_notes": unver_notes,
                    "hit_frame_rel": trace.get("hit_frame_rel"),
                    "hit_frame_abs": cand_hit_abs,
                    "baseline_hit_frame_rel": baseline_trace.get("hit_frame_rel"),
                    "baseline_hit_frame_abs": base_hit_abs,
                    "hit_timing_shift_frames": hit_shift,
                    "hit_timing_aligned": hit_timing_aligned,
                    "timing_aligned_control": aligned_ctrl,
                    "hit_p1_x": trace.get("hit_p1_x"),
                    "hit_p2_x": trace.get("hit_p2_x"),
                    "hit_dx": trace.get("hit_dx"),
                })

                dmg_mode = str(exp_spec.get("damage_target_mode") or "config_damage").lower()
                exp_dmg_target = exp_spec.get("expected_damage_target")
                exp_dmg_delta = exp_spec.get("expected_damage_delta")
                dmg_dir = str(exp_spec.get("damage_direction") or "").lower()
                frames_unch = bool(exp_spec.get("frames_unchanged", False))
                eff_preserve_dmg = bool(exp_spec.get("preserve_damage", preserve_damage))

                # 0. R5-06: Explicit numeric goal that failed to parse into structured numbers MUST NOT pass!
                if exp_spec.get("explicit_numeric_intent") and not exp_spec.get("numeric_parse_ok", True):
                    return {
                        **base_out,
                        **extra_hit,
                        "status": "inconclusive",
                        "passed": False,
                        "triggered": True,
                        "precondition_met": False,
                        "reason": (
                            f"动作 #{exp_anim} 的本轮目标包含明确数值要求（「{exp_spec.get('goal_text') or ''}」），"
                            "但结构化目标值缺失或未能解析，禁止按任意改动判绿；请先澄清或从可信记录恢复确切目标值。"
                        ),
                        "player_summary": "本轮数值目标未能解析，需澄清确切数字后复测",
                    }

                # 0.5. R5-07 / R5-08: Field-level whitelist & named protected field violations MUST FAIL!
                if field_viols:
                    v_msgs = [str(v.get("minimal_fix") or v.get("message") or "") for v in field_viols if v]
                    joined_v = "；".join(v_msgs[:4])
                    return {
                        **base_out,
                        **extra_hit,
                        "status": "fail",
                        "passed": False,
                        "triggered": True,
                        "precondition_met": True,
                        "repair_instruction": joined_v,
                        "reason": f"动作 #{exp_anim} 触发字段保护/白名单拦截：{joined_v}",
                        "player_summary": f"存在未授权字段改动：{joined_v}",
                    }

                # 1. Check strict frame protection FIRST (B02: accidental frame edit MUST FAIL!)
                if frames_unch and cfg_frame_deltas:
                    non_zero_f = {k: v for k, v in cfg_frame_deltas.items() if int(v or 0) != 0}
                    if non_zero_f:
                        f_str = ", ".join(f"{k}:{v:+d}f" for k, v in non_zero_f.items())
                        return {
                            **base_out,
                            **extra_hit,
                            "status": "fail",
                            "passed": False,
                            "triggered": True,
                            "precondition_met": True,
                            "reason": f"本轮明确要求不改动任何帧数，但动作 #{exp_anim} 帧数发生了意外变化（{f_str}）",
                            "player_summary": f"要求不动帧数，但实际帧数发生改动（{f_str}）",
                        }

                # 2. Intentional damage modification (B02 + R5-02/03/05: exact absolute target AND relative delta vs round start!)
                has_dmg_goal = (not eff_preserve_dmg) and (
                    exp_dmg_target is not None
                    or exp_dmg_delta is not None
                    or dmg_dir in ("increase", "decrease", "set")
                    or "damage" in (exp_spec.get("target_aspects") or [])
                )
                if has_dmg_goal:
                    # Resolve concrete target value & signed delta relative to round-start baseline!
                    want_target = int(exp_dmg_target) if exp_dmg_target is not None else (
                        (int(cfg_dmg_base) + int(exp_dmg_delta))
                        if (cfg_dmg_base is not None and exp_dmg_delta is not None)
                        else None
                    )
                    want_delta = (
                        (int(want_target) - int(cfg_dmg_base))
                        if (want_target is not None and cfg_dmg_base is not None)
                        else (int(exp_dmg_delta) if exp_dmg_delta is not None else None)
                    )
                    van_ref_note = (
                        f"（累计对比原版 {cfg_van_dmg}→{cfg_dmg_cand}，{cfg_van_delta:+d}）"
                        if (cfg_van_dmg is not None and cfg_dmg_base is not None and int(cfg_van_dmg) != int(cfg_dmg_base) and cfg_van_delta is not None)
                        else ""
                    )

                    if dmg_mode == "runtime_hp_drop":
                        rt_want_target = int(exp_dmg_target) if exp_dmg_target is not None else (
                            (int(base_dmg) + int(exp_dmg_delta))
                            if (base_dmg is not None and exp_dmg_delta is not None)
                            else None
                        )
                        rt_want_delta = (
                            (int(rt_want_target) - int(base_dmg))
                            if (rt_want_target is not None and base_dmg is not None)
                            else (int(exp_dmg_delta) if exp_dmg_delta is not None else None)
                        )
                        if not hit_timing_aligned and (cand_hit_abs is not None and base_hit_abs is not None):
                            return {
                                **base_out,
                                **extra_hit,
                                "status": "inconclusive",
                                "passed": False,
                                "triggered": True,
                                "precondition_met": False,
                                "reason": (
                                    f"本轮目标口径为实机扣血变化（预期 {rt_want_delta:+d}），但基准与当前命中时刻未对齐"
                                    f"（abs {base_hit_abs} vs {cand_hit_abs}，未对齐扣血 {base_dmg}→{dmg}），缺少可比基准证据，标为未确认"
                                    if rt_want_delta is not None else
                                    f"本轮目标口径为实机扣血变化，但命中时刻未对齐（abs {base_hit_abs} vs {cand_hit_abs}），标为未确认"
                                ),
                                "player_summary": "实机扣血目标缺少同命中时刻可比基准，标为未确认",
                            }
                        expected_hp = exp_spec.get("expected_damage_start")
                        if expected_hp is not None and base_dmg != int(expected_hp):
                            note = f"实机扣血起点与要求不符，输入 {expected_hp}，同条件实测 {base_dmg}。请核对测试条件和起点。"
                            return {**base_out, **extra_hit, "status": "fail", "passed": False,
                                    "triggered": True, "precondition_met": False,
                                    "reason": note, "player_summary": note}
                        if rt_want_delta is not None and eff_rt_delta != int(rt_want_delta):
                            gap_rt = (int(rt_want_target) - int(eff_rt_cand)) if rt_want_target is not None else (int(rt_want_delta) - int(eff_rt_delta))
                            rep_instr = (
                                f"实机扣血起点 {base_dmg}，目标 {rt_want_target}，当前 {eff_rt_cand}，需{'补' if gap_rt > 0 else '减'} {abs(gap_rt)}"
                                if rt_want_target is not None else ""
                            )
                            dir_word = "多" if eff_rt_delta > 0 else ("少" if eff_rt_delta < 0 else "变化")
                            r_msg = (
                                f"目标要求实机扣血相对{base_lbl_txt}变化 {rt_want_delta:+d}"
                                f"{(f'（目标 {rt_want_target}）' if rt_want_target is not None else '')}，"
                                f"但实际为 {eff_rt_cand}（较起点{dir_word} {abs(eff_rt_delta)}、距目标差 {abs(gap_rt)}；{base_lbl_txt} {base_dmg} → 当前 {eff_rt_cand}）"
                            )
                            return {
                                **base_out,
                                **extra_hit,
                                "status": "fail",
                                "passed": False,
                                "triggered": True,
                                "precondition_met": True,
                                "runtime_damage_fix": {"baseline": base_dmg, "target": rt_want_target,
                                                       "current": eff_rt_cand, "config_current": cfg_dmg_cand},
                                "repair_instruction": rep_instr,
                                "reason": r_msg,
                                "player_summary": r_msg,
                            }
                        if dmg_dir == "increase" and eff_rt_delta <= 0:
                            return {
                                **base_out, **extra_hit, "status": "fail", "passed": False, "triggered": True, "precondition_met": True,
                                "reason": f"目标要求实机扣血增加，但实际扣血变化为 {eff_rt_delta:+d}（{base_lbl_txt} {base_dmg} → 当前 {eff_rt_cand}）",
                                "player_summary": f"实机扣血未按要求增加（{base_dmg} → {eff_rt_cand}）",
                            }
                        if dmg_dir == "decrease" and eff_rt_delta >= 0:
                            return {
                                **base_out, **extra_hit, "status": "fail", "passed": False, "triggered": True, "precondition_met": True,
                                "reason": f"目标要求实机扣血降低，但实际扣血变化为 {eff_rt_delta:+d}（{base_lbl_txt} {base_dmg} → 当前 {eff_rt_cand}）",
                                "player_summary": f"实机扣血未按要求降低（{base_dmg} → {eff_rt_cand}）",
                            }
                        return {
                            **base_out,
                            **extra_hit,
                            "status": "pass",
                            "passed": True,
                            "triggered": True,
                            "precondition_met": True,
                            "reason": (
                                f"动作 #{exp_anim} 在校准距离 {used_dist}px 真实命中："
                                f"配置伤害（相对{base_lbl_txt}）{cfg_dmg_base}→{cfg_dmg_cand}（Δ={cfg_dmg_delta:+d}）{van_ref_note}，"
                                f"同条件实机扣血 {base_dmg}→{eff_rt_cand}（Δ={eff_rt_delta:+d}），符合本轮实机扣血目标"
                                if cfg_dmg_delta is not None else
                                f"动作 #{exp_anim} 校准命中实机扣血 {base_dmg}→{eff_rt_cand}（Δ={eff_rt_delta:+d}），符合本轮目标"
                            ),
                            "player_summary": f"已真实打中对手（距离 {used_dist}px），实机扣血 {base_dmg} → {eff_rt_cand}（Δ={eff_rt_delta:+d}），符合目标",
                        }

                    # Default mode: `config_damage` (strictly verify exact target_value & delta against round_start!)
                    if want_target is not None and cfg_dmg_cand is not None and cfg_dmg_base is not None:
                        if int(cfg_dmg_cand) != int(want_target):
                            d_from_start = int(cfg_dmg_cand) - int(cfg_dmg_base)
                            gap = int(want_target) - int(cfg_dmg_cand)
                            fix_verb = "补" if gap > 0 else "减"
                            rep_instr = f"起点 {cfg_dmg_base}，目标 {want_target}，当前 {cfg_dmg_cand}，需{fix_verb} {abs(gap)}"
                            if d_from_start == 0:
                                delta_desc = "相对起点未变化"
                            elif d_from_start < 0:
                                delta_desc = f"较起点少 {abs(d_from_start)}"
                            else:
                                delta_desc = f"较起点多 {abs(d_from_start)}"
                            r_msg = (
                                f"目标要求配置伤害从起点 {cfg_dmg_base} 改到 {want_target}"
                                f"（Δ={want_delta:+d}），但当前为 {cfg_dmg_cand}"
                                f"（{delta_desc}、距目标差 {abs(gap)}；实机扣血 {base_dmg}→{eff_rt_cand}）。"
                                f"建议修正：{rep_instr}"
                            )
                            return {
                                **base_out,
                                **extra_hit,
                                "status": "fail",
                                "passed": False,
                                "triggered": True,
                                "precondition_met": True,
                                "expected_target_value": want_target,
                                "repair_instruction": rep_instr,
                                "reason": r_msg,
                                "player_summary": f"配置伤害未达标：{rep_instr}（{delta_desc}、距目标差 {abs(gap)}）",
                            }
                    elif want_delta is not None:
                        if cfg_dmg_delta is not None and cfg_dmg_delta != int(want_delta):
                            gap = int(want_delta) - int(cfg_dmg_delta)
                            rep_instr = (
                                f"起点 {cfg_dmg_base}，目标 {int(cfg_dmg_base) + int(want_delta)}，当前 {cfg_dmg_cand}，需{'补' if gap > 0 else '减'} {abs(gap)}"
                                if (cfg_dmg_base is not None and cfg_dmg_cand is not None)
                                else ""
                            )
                            r_msg = f"目标要求配置伤害变化 {want_delta:+d}，但实际变化为 {cfg_dmg_delta:+d}（配置 {cfg_dmg_base}→{cfg_dmg_cand}，实机 {base_dmg}→{eff_rt_cand}）"
                            return {
                                **base_out, **extra_hit, "status": "fail", "passed": False, "triggered": True, "precondition_met": True,
                                "repair_instruction": rep_instr, "reason": r_msg, "player_summary": r_msg,
                            }
                        if cfg_dmg_delta is None and eff_rt_delta != int(want_delta):
                            r_msg = f"目标要求伤害变化 {want_delta:+d}，但实机扣血变化为 {eff_rt_delta:+d}（{base_lbl_txt} {base_dmg}→当前 {eff_rt_cand}）"
                            return {
                                **base_out, **extra_hit, "status": "fail", "passed": False, "triggered": True, "precondition_met": True,
                                "reason": r_msg, "player_summary": r_msg,
                            }
                    else:
                        if dmg_dir == "increase" and ((cfg_dmg_delta is not None and cfg_dmg_delta <= 0) or (cfg_dmg_delta is None and eff_rt_delta <= 0)):
                            return {
                                **base_out, **extra_hit, "status": "fail", "passed": False, "triggered": True, "precondition_met": True,
                                "reason": f"目标要求提高伤害，但实际未增加（配置 {cfg_dmg_base}→{cfg_dmg_cand}，实机 {base_dmg}→{eff_rt_cand}）",
                                "player_summary": "伤害未按目标提高",
                            }
                        if dmg_dir == "decrease" and ((cfg_dmg_delta is not None and cfg_dmg_delta >= 0) or (cfg_dmg_delta is None and eff_rt_delta >= 0)):
                            return {
                                **base_out, **extra_hit, "status": "fail", "passed": False, "triggered": True, "precondition_met": True,
                                "reason": f"目标要求降低伤害，但实际未降低（配置 {cfg_dmg_base}→{cfg_dmg_cand}，实机 {base_dmg}→{eff_rt_cand}）",
                                "player_summary": "伤害未按目标降低",
                            }

                    if want_delta is not None and hit_timing_aligned and eff_rt_delta != int(want_delta):
                        r_msg = (
                            f"配置伤害已改为 {cfg_dmg_base}→{cfg_dmg_cand}（Δ={cfg_dmg_delta:+d}），"
                            f"但同命中时刻实机扣血为 {base_dmg}→{eff_rt_cand}（Δ={eff_rt_delta:+d}），与目标 {want_delta:+d} 不一致"
                        )
                        return {
                            **base_out, **extra_hit, "status": "fail", "passed": False, "triggered": True, "precondition_met": True,
                            "reason": r_msg, "player_summary": r_msg,
                        }

                    align_note = (
                        f"（命中帧偏移 {hit_shift:+d}f；对齐绝对命中帧 abs={aligned_ctrl.get('aligned_hit_frame_abs')} 后实机扣血 {base_dmg}→{eff_rt_cand}）"
                        if (hit_shift != 0 and aligned_ctrl and aligned_ctrl.get("hit_timing_aligned"))
                        else ""
                    )
                    unver_tag = f"；未单独实测项：{'；'.join(unver_notes)}" if unver_notes else ""
                    already_sat = bool(
                        exp_dmg_target is not None
                        and cfg_dmg_base is not None
                        and cfg_dmg_cand is not None
                        and int(cfg_dmg_base) == int(exp_dmg_target)
                        and int(cfg_dmg_cand) == int(exp_dmg_target)
                    )
                    if already_sat:
                        return {
                            **base_out,
                            **extra_hit,
                            "status": "pass",
                            "passed": True,
                            "triggered": True,
                            "precondition_met": True,
                            "already_satisfied_at_baseline": True,
                            "reason": (
                                f"起点已满足：动作 #{exp_anim} 目标配置伤害 {want_target} 与{base_lbl_txt} {cfg_dmg_base} 一致"
                                f"（无需额外数值改动），校准距离 {used_dist}px 实机命中扣血 {base_dmg}→{eff_rt_cand} 验证通过{van_ref_note}{unver_tag}"
                            ),
                            "player_summary": f"起点已满足（目标 {want_target} 与本轮起点 {cfg_dmg_base} 一致，实机命中扣血 {eff_rt_cand}）",
                        }
                    return {
                        **base_out,
                        **extra_hit,
                        "status": "pass",
                        "passed": True,
                        "triggered": True,
                        "precondition_met": True,
                        "reason": (
                            f"动作 #{exp_anim} 在校准距离 {used_dist}px 真实命中："
                            f"配置伤害（相对{base_lbl_txt}）{cfg_dmg_base}→{cfg_dmg_cand}（Δ={cfg_dmg_delta:+d}）{van_ref_note}，"
                            f"同条件实机扣血 {base_dmg}→{eff_rt_cand}（Δ={eff_rt_delta:+d}），符合本轮伤害目标{align_note}{unver_tag}"
                            if cfg_dmg_delta is not None else
                            f"动作 #{exp_anim} 校准命中：实机扣血 {base_dmg}→{eff_rt_cand}（Δ={eff_rt_delta:+d}），符合本轮目标{align_note}{unver_tag}"
                        ),
                        "player_summary": (
                            f"已真实打中（距离 {used_dist}px）：配置伤害 {cfg_dmg_base}→{cfg_dmg_cand}{van_ref_note}，实机扣血 {base_dmg}→{eff_rt_cand}，符合目标"
                            if cfg_dmg_delta is not None else
                            f"已真实打中（距离 {used_dist}px）：实机扣血 {base_dmg}→{eff_rt_cand}，符合目标"
                        ),
                    }

                # 3. Protected damage (`preserve_damage=True` — default safe guard, + B06 hit-timing honesty!)
                if eff_preserve_dmg:
                    if cfg_dmg_delta is not None and cfg_dmg_delta != 0:
                        return {
                            **base_out,
                            **extra_hit,
                            "status": "fail",
                            "passed": False,
                            "triggered": True,
                            "precondition_met": True,
                            "reason": (
                                f"命中伤害发生变化：配置伤害 {cfg_dmg_base}→{cfg_dmg_cand}（Δ={cfg_dmg_delta:+d}），"
                                f"实机扣血 原版 {base_dmg} → 当前 {dmg}（Δ={d_delta:+d}），与保持原伤害要求不符"
                            ),
                            "player_summary": f"要求保持伤害不变，但配置与实机伤害均发生变化（配置 {cfg_dmg_base}→{cfg_dmg_cand}，实机 {base_dmg}→{dmg}）",
                        }
                    if d_delta != 0:
                        # B06: Config damage is UNCHANGED (cfg_dmg_delta == 0), yet raw runtime HP drop differed!
                        if cfg_dmg_delta == 0:
                            if dmg_mode == "runtime_hp_drop":
                                return {
                                    **base_out,
                                    **extra_hit,
                                    "status": "fail",
                                    "passed": False,
                                    "triggered": True,
                                    "precondition_met": True,
                                    "reason": f"配置伤害未变（{cfg_dmg_base}），但本轮明确限制实机扣血不变，实测扣血 {base_dmg} → {dmg}（Δ={d_delta:+d}）",
                                    "player_summary": f"实机扣血发生变化（{base_dmg} → {dmg}），不满足实机扣血不变限制",
                                }
                            if aligned_ctrl and aligned_ctrl.get("hit_timing_aligned") and int(aligned_ctrl.get("aligned_damage_delta", 99)) == 0:
                                return {
                                    **base_out,
                                    **extra_hit,
                                    "status": "pass",
                                    "passed": True,
                                    "triggered": True,
                                    "precondition_met": True,
                                    "reason": (
                                        f"配置伤害未变（{cfg_dmg_base}→{cfg_dmg_cand}）；因起手变化导致命中时刻偏移 {hit_shift:+d}f"
                                        f"（未对齐实机扣血 {base_dmg}→{dmg}），对齐绝对命中时刻 abs={aligned_ctrl.get('aligned_hit_frame_abs')} 复测后"
                                        f"实机扣血一致（{aligned_ctrl.get('aligned_baseline_damage')}→{aligned_ctrl.get('aligned_candidate_damage')}，Δ=+0）"
                                    ),
                                    "player_summary": (
                                        f"配置伤害未变 ({cfg_dmg_base})；对齐绝对命中帧后实机扣血一致 ({aligned_ctrl.get('aligned_candidate_damage')})，"
                                        f"未对齐时的 {base_dmg}→{dmg} 系命中时刻偏移 {hit_shift:+d}f 所致"
                                    ),
                                }
                            return {
                                **base_out,
                                **extra_hit,
                                "status": "inconclusive",
                                "passed": False,
                                "triggered": True,
                                "precondition_met": False,
                                "reason": (
                                    f"配置未变（伤害参数={cfg_dmg_base}），本次实机扣血有差异（原版 {base_dmg} → 当前 {dmg}，Δ={d_delta:+d}，"
                                    f"命中时刻偏移 {hit_shift:+d}f），原因待核实（不直接断言误改了伤害参数）"
                                ),
                                "player_summary": f"配置未变 ({cfg_dmg_base})，本次扣血有差异（{base_dmg}→{dmg}），原因待核实",
                            }
                        # No config info supplied (standalone trace test): fail strictly as before (R03 parity!)
                        return {
                            **base_out,
                            **extra_hit,
                            "status": "fail",
                            "passed": False,
                            "triggered": True,
                            "precondition_met": True,
                            "reason": (
                                f"命中伤害发生变化：原版 {base_dmg} → 当前 {dmg}（Δ={d_delta:+d}），"
                                "与保持原伤害要求不符"
                            ),
                            "player_summary": f"招式已打中对手，但伤害从原版 {base_dmg} 变成了 {dmg}（与要求不符）",
                        }
                return {
                    **base_out,
                    **extra_hit,
                    "status": "pass",
                    "passed": True,
                    "triggered": True,
                    "precondition_met": True,
                    "reason": (
                        f"动作 #{exp_anim} 在校准距离 {used_dist}px 真实命中"
                        f"（原版伤害 {base_dmg} vs 当前伤害 {dmg}，Δ={d_delta:+d}，P2受击={hit_states_seen}）"
                    ),
                    "player_summary": (
                        f"已真实打中对手（距离 {used_dist}px），伤害维持 {dmg} 不变"
                        if d_delta == 0
                        else f"已真实打中对手（距离 {used_dist}px），伤害 {base_dmg} → {dmg}"
                    ),
                }
            # Candidate hit even though baseline didn't at same gap
            return {
                **base_out,
                **extra_hit,
                "status": "pass",
                "passed": True,
                "triggered": True,
                "precondition_met": True,
                "reason": f"动作 #{exp_anim} 在距离 {used_dist}px 真实命中（伤害 {dmg}，P2受击={hit_states_seen}）",
                "player_summary": f"已真实打中对手，造成 {dmg} 点伤害",
            }

        # Standalone hit evaluation (no baseline_trace supplied)
        if not hit_confirmed:
            return {
                **base_out,
                **extra_hit,
                "status": "fail",
                "passed": False,
                "triggered": True,
                "precondition_met": False,
                "reason": (
                    f"动作 #{exp_anim} 已出招但未打中对手（距离 {used_dist}px，掉血次数={p2_hit_drops}，"
                    f"伤害={dmg}，P2状态={sorted(p2_states)}），不能判定命中与伤害通过"
                ),
                "player_summary": "目标招式已出招，未打中对手，伤害尚未验证",
            }
        return {
            **base_out,
            **extra_hit,
            "status": "pass",
            "passed": True,
            "triggered": True,
            "precondition_met": True,
            "reason": (
                f"动作 #{exp_anim} 已真实命中（距离 {used_dist}px，伤害={dmg}，"
                f"掉血次数={p2_hit_drops}，P2受击={hit_states_seen}）"
            ),
            "player_summary": f"已真实打中对手，造成 {dmg} 点伤害",
        }

    if effective_kind == "move_whiff_timing":
        exp_anim = int(scenario.get("expected_anim") or 0)
        hit_anim = (exp_anim in anims_set) if exp_anim else bool(anims_set)
        cand_anim_frames = int((trace.get("p1_anim_frame_counts") or {}).get(str(exp_anim), 0))
        cand_actionable_f = trace.get("earliest_actionable_frame")
        guard_proof_verified = bool(trace.get("guard_proof_verified", False))
        # STRICT R04: NEVER report earliest_guard_frame without real opponent-attack guard proof!
        cand_guard_f = trace.get("earliest_guard_frame") if guard_proof_verified else None
        had_contact = bool(
            (p2_hit_drops > 0)
            or (dmg > 0)
            or bool(p2_states & (_P2_HIT_REACTION_STATES | _P2_GUARD_STATES))
        )
        if guard_proof_verified and cand_guard_f is not None:
            timing_label = f"第 {cand_guard_f} 帧起可防住反击（已实测对手反攻防御）"
        elif cand_actionable_f is not None:
            timing_label = f"约第 {cand_actionable_f} 帧可操作（尚未验证能否防住反击）"
        else:
            timing_label = "观察窗口内未测到回中性可操作帧"

        extra_whiff: dict[str, Any] = {
            "anim_id": exp_anim,
            "expected_anim": exp_anim,
            "distance": int(trace.get("distance") or scenario.get("distance") or 160),
            "anim_active_ticks": cand_anim_frames,
            "earliest_actionable_frame": cand_actionable_f,
            "earliest_guard_frame": cand_guard_f,
            "guard_proof_verified": guard_proof_verified,
            "timing_label": timing_label,
            "whiff_zero_contact": not had_contact,
        }
        if baseline_trace is not None:
            base_eaf = baseline_trace.get("earliest_actionable_frame")
            base_anim_frames = int((baseline_trace.get("p1_anim_frame_counts") or {}).get(str(exp_anim), 0))
            base_gpv = bool(baseline_trace.get("guard_proof_verified", False))
            base_guard_f = baseline_trace.get("earliest_guard_frame") if base_gpv else None
            extra_whiff["baseline_anim_ticks"] = base_anim_frames
            extra_whiff["anim_ticks_delta"] = cand_anim_frames - base_anim_frames
            extra_whiff["baseline_earliest_actionable_frame"] = base_eaf
            extra_whiff["baseline_earliest_guard_frame"] = base_guard_f
            if cand_actionable_f is not None and base_eaf is not None:
                extra_whiff["actionable_delta_frames"] = int(cand_actionable_f) - int(base_eaf)
            if guard_proof_verified and base_gpv and cand_guard_f is not None and base_guard_f is not None:
                extra_whiff["guard_delta_frames"] = int(cand_guard_f) - int(base_guard_f)

        if not hit_anim:
            return {
                **base_out,
                **extra_whiff,
                "status": "fail",
                "passed": False,
                "triggered": False,
                "precondition_met": True,
                "reason": f"未观察到目标动作 #{exp_anim} 挥空出招，实际出现 {anims_seen}",
                "player_summary": f"动作 #{exp_anim} 挥空测试未出招",
            }
        if had_contact:
            return {
                **base_out,
                **extra_whiff,
                "status": "fail",
                "passed": False,
                "triggered": True,
                "precondition_met": False,
                "reason": (
                    f"挥空节奏用例意外接触对手（伤害={dmg}, 掉血={p2_hit_drops}, P2状态={sorted(p2_states)}），"
                    "不能当作挥空收招证据"
                ),
                "player_summary": "挥空测试意外打到了对手，请拉远距离重测",
            }
        if cand_actionable_f is None:
            return {
                **base_out,
                **extra_whiff,
                "status": "inconclusive",
                "passed": False,
                "triggered": True,
                "precondition_met": True,
                "reason": f"动作 #{exp_anim} 已挥空出招（持续 {cand_anim_frames}f），但观察窗口内未恢复至可操作状态",
                "player_summary": "动作已挥空，但未测完收招恢复时间",
            }
        exp_spec_w = scenario.get("expected_spec") if isinstance(scenario.get("expected_spec"), dict) else {}
        cfg_diff_w = scenario.get("config_diff") if isinstance(scenario.get("config_diff"), dict) else {}
        cfg_fd_w = cfg_diff_w.get("frame_deltas") if isinstance(cfg_diff_w.get("frame_deltas"), dict) else {}
        cand_fd_w = cfg_diff_w.get("current_frame_data") if isinstance(cfg_diff_w.get("current_frame_data"), dict) else {}
        extra_whiff["expected_spec"] = exp_spec_w
        extra_whiff["config_frame_deltas"] = cfg_fd_w
        extra_whiff["baseline_label"] = str(cfg_diff_w.get("baseline_label") or "本轮起点")

        w_viols = [v for v in (cfg_diff_w.get("field_violations") or []) if isinstance(v, dict) and v.get("field") in ("dur", "keyframe_count")]
        if w_viols:
            joined_wv = "；".join(str(v.get("minimal_fix") or v.get("message") or "") for v in w_viols[:3])
            return {
                **base_out,
                **extra_whiff,
                "status": "fail",
                "passed": False,
                "triggered": True,
                "precondition_met": True,
                "repair_instruction": joined_wv,
                "reason": f"动作 #{exp_anim} 触发帧数保护/白名单拦截：{joined_wv}",
                "player_summary": f"存在未授权帧数改动：{joined_wv}",
            }

        if exp_spec_w.get("frames_unchanged"):
            bad_f = {k: v for k, v in cfg_fd_w.items() if int(v or 0) != 0}
            if bad_f or (extra_whiff.get("anim_ticks_delta") not in (None, 0)):
                detail = ", ".join(f"{k}:{v:+d}f" for k, v in bad_f.items()) if bad_f else f"实机总时长变化 {int(extra_whiff['anim_ticks_delta']):+d}f"
                return {
                    **base_out,
                    **extra_whiff,
                    "status": "fail",
                    "passed": False,
                    "triggered": True,
                    "precondition_met": True,
                    "reason": f"本轮明确要求不改任何帧数，但动作 #{exp_anim} 帧数发生了意外变化（{detail}）",
                    "player_summary": f"要求不改帧数，但实际帧数发生了变化（{detail}）",
                }

        # Check phase-specific protected aspects (e.g. startup/active protected while recovery is allowed to change!)
        prot_phases_w = [a for a in (exp_spec_w.get("protected_aspects") or []) if a in ("startup", "active", "recovery")]
        if prot_phases_w and cfg_fd_w:
            bad_p = {k: int(cfg_fd_w[k]) for k in prot_phases_w if cfg_fd_w.get(k) is not None and int(cfg_fd_w[k]) != 0}
            if bad_p:
                detail = ", ".join(f"{k}:{v:+d}f" for k, v in bad_p.items())
                return {
                    **base_out,
                    **extra_whiff,
                    "status": "fail",
                    "passed": False,
                    "triggered": True,
                    "precondition_met": True,
                    "reason": f"动作 #{exp_anim} 保护阶段帧数发生了意外变化（{detail}）",
                    "player_summary": f"保护的帧段发生了意外改动（{detail}）",
                }

        if exp_spec_w.get("total_frames_unchanged"):
            tot_d = cfg_fd_w.get("total")
            if (tot_d is not None and int(tot_d) != 0) or (extra_whiff.get("anim_ticks_delta") not in (None, 0)):
                return {
                    **base_out,
                    **extra_whiff,
                    "status": "fail",
                    "passed": False,
                    "triggered": True,
                    "precondition_met": True,
                    "reason": f"本轮约束总时长/总帧数不变，但动作 #{exp_anim} 总时长发生了变化（配置 Δ={tot_d}f，实机 Δ={extra_whiff.get('anim_ticks_delta')}f）",
                    "player_summary": "未满足「总时长不变」约束",
                }
        exp_ft_map = exp_spec_w.get("expected_frame_targets") if isinstance(exp_spec_w.get("expected_frame_targets"), dict) else {}
        if exp_ft_map and cand_fd_w:
            mismatches_t = []
            for k_f, want_t in exp_ft_map.items():
                got_t = cand_fd_w.get(k_f)
                if got_t is not None and int(got_t) != int(want_t):
                    mismatches_t.append(f"{k_f}: 目标 {int(want_t)}f 实际 {int(got_t)}f")
            if mismatches_t:
                return {
                    **base_out,
                    **extra_whiff,
                    "status": "fail",
                    "passed": False,
                    "triggered": True,
                    "precondition_met": True,
                    "reason": f"动作 #{exp_anim} 帧数终值与本轮目标不一致（{'；'.join(mismatches_t)}）",
                    "player_summary": f"帧数终值未达标（{'；'.join(mismatches_t)}）",
                }
        exp_fd_map = exp_spec_w.get("expected_frame_deltas") if isinstance(exp_spec_w.get("expected_frame_deltas"), dict) else {}
        if exp_fd_map and cfg_fd_w:
            mismatches = []
            for k_f, want_v in exp_fd_map.items():
                got_v = cfg_fd_w.get(k_f)
                if got_v is not None and int(got_v) != int(want_v):
                    mismatches.append(f"{k_f}: 预期{int(want_v):+d}f 实际{int(got_v):+d}f")
            if mismatches:
                return {
                    **base_out,
                    **extra_whiff,
                    "status": "fail",
                    "passed": False,
                    "triggered": True,
                    "precondition_met": True,
                    "reason": f"动作 #{exp_anim} 帧数调整与本轮目标不一致（{'；'.join(mismatches)}）",
                    "player_summary": f"帧数改动未达预期（{'；'.join(mismatches)}）",
                }
        exp_fdir_map = exp_spec_w.get("expected_frame_directions") if isinstance(exp_spec_w.get("expected_frame_directions"), dict) else {}
        if exp_fdir_map and cfg_fd_w:
            dir_mismatches = []
            for k_f, want_d in exp_fdir_map.items():
                if k_f in exp_ft_map or k_f in exp_fd_map:
                    continue
                got_v = cfg_fd_w.get(k_f)
                if got_v is None:
                    continue
                if want_d == "decrease" and int(got_v) >= 0:
                    dir_mismatches.append(f"{k_f}: 要求缩短但实际变化 {int(got_v):+d}f")
                elif want_d == "increase" and int(got_v) <= 0:
                    dir_mismatches.append(f"{k_f}: 要求加长但实际变化 {int(got_v):+d}f")
            if dir_mismatches:
                return {
                    **base_out,
                    **extra_whiff,
                    "status": "fail",
                    "passed": False,
                    "triggered": True,
                    "precondition_met": True,
                    "reason": f"动作 #{exp_anim} 帧数调整方向未满足本轮目标（{'；'.join(dir_mismatches)}）",
                    "player_summary": f"帧数未按目标方向调整（{'；'.join(dir_mismatches)}）",
                }

        base_fd_w = cfg_diff_w.get("baseline_frame_data") if isinstance(cfg_diff_w.get("baseline_frame_data"), dict) else {}
        already_sat_w = bool(
            exp_ft_map
            and base_fd_w
            and cand_fd_w
            and all(
                base_fd_w.get(k_f) is not None
                and cand_fd_w.get(k_f) is not None
                and int(base_fd_w[k_f]) == int(want_t)
                and int(cand_fd_w[k_f]) == int(want_t)
                for k_f, want_t in exp_ft_map.items()
            )
        )
        delta_note = ""
        if extra_whiff.get("actionable_delta_frames") is not None:
            b_lbl_w = str(cfg_diff_w.get("baseline_label") or "基准")
            delta_note = f"，较{b_lbl_w}变化 {int(extra_whiff['actionable_delta_frames']):+d}f"
        sat_prefix = "起点已满足（目标帧数与本轮起点一致，无需额外改动）：" if already_sat_w else ""
        return {
            **base_out,
            **extra_whiff,
            **({"already_satisfied_at_baseline": True} if already_sat_w else {}),
            "status": "pass",
            "passed": True,
            "triggered": True,
            "precondition_met": True,
            "reason": f"{sat_prefix}动作 #{exp_anim} 挥空零接触完成（持续 {cand_anim_frames}f，{timing_label}{delta_note}）",
            "player_summary": f"{'起点已满足 · ' if already_sat_w else ''}{timing_label}{delta_note}",
        }

    # --- 6. Normal Chain & Native Preserved ---
    if kind == "normal_chain":
        req_anims = [int(a) for a in (scenario.get("expected_anims") or [])]
        missing_a = [a for a in req_anims if a not in anims_set]
        ok = len(missing_a) == 0 and (dmg > 0 or not req_anims)
        return {
            **base_out,
            "status": "pass" if ok else "fail",
            "passed": ok,
            "triggered": len(missing_a) == 0,
            "precondition_met": True,
            "reason": f"普攻连段 {req_anims} 全部命中（伤害={dmg}）" if ok else f"缺少预期普攻动作 {missing_a}（实际出现 {anims_seen}）",
        }

    if kind == "native_preserved":
        any_anims = [int(a) for a in (scenario.get("expected_anims_any") or [])]
        anim_hit = any(a in anims_set for a in any_anims) if any_anims else False
        ev_hit = anim_hit or sp_spent > 0 or subs > 0 or ("0x21" in states_seen) or ("0x22" in states_seen)
        return {
            **base_out,
            "status": "pass" if ev_hit else "fail",
            "passed": ev_hit,
            "triggered": ev_hit,
            "precondition_met": True,
            "reason": f"原版保留招式正常触发（anims={anims_seen}, SP消耗={sp_spent}, 伤害={dmg}）" if ev_hit else f"原版保留招式未观察到触发（anims={anims_seen}）",
        }

    # --- 7. General Special / Skill-Forge Move ---
    exp_anim = int(scenario.get("expected_anim") or 0)
    exp_tag = str(scenario.get("expected_custom_tag") or "").upper()
    anim_matched = (exp_anim in anims_set) if (exp_anim and exp_anim not in _NEUTRAL_NORMAL_ANIMS) else False
    tag_matched = (exp_tag in tags_seen) if exp_tag else bool(tags_seen)
    state_matched = ("0x21" in states_seen) or ("0x22" in states_seen)
    effect_matched = (subs > 0) or (hp_gain > 0) or (sp_spent > 0) or refl
    # Never pass a special solely from stray normal-attack damage without special state/anim/tag/effect!
    triggered = tag_matched or anim_matched or (state_matched and (effect_matched or dmg > 0)) or effect_matched
    return {
        **base_out,
        "status": "pass" if triggered else "fail",
        "passed": triggered,
        "triggered": triggered,
        "precondition_met": True,
        "reason": (
            f"技能触发已证实（anims={anims_seen}, tags={sorted(tags_seen)}, 伤害={dmg}, 子物体={subs}, SP消耗={sp_spent}）"
            if triggered
            else f"未观察到目标技能触发（期望 anim={exp_anim} / tag={exp_tag or '任意'}，实际 anims={anims_seen}）"
        ),
    }
