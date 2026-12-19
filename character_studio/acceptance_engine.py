# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Unified Honest Acceptance Model & Content Integrity Engine (v2.2).

Separates 5 independent dimensions so missing backends, placeholder sprites, untouched templates,
or incomplete scenario runs can NEVER produce a false "ALL PASS / READY TO PUBLISH":
  1. `technical`: VDP/tiles, palette, command conflicts, Skill-Forge lint, ROM patch build.
  2. `content`  : Route-aware asset/modification integrity (pixel-hash placeholder & template detection).
  3. `runtime`  : Exact planned vs executed case_id reconciliation, backend detection & missing deps.
  4. `review`   : Human-only approval state (`pending` / `approved` / `needs_changes`).
  5. `delivery` : Exported / installed / activated / readback facts (never auto-flipped by acceptance).
"""
from __future__ import annotations

import hashlib
import os
import time
import uuid
from pathlib import Path
from typing import Any

import numpy as np

_TEMPLATE_PIXEL_HASHES_CACHE: set[str] | None = None


def _arr_pixel_hash(arr: np.ndarray) -> str:
    return hashlib.sha256(np.ascontiguousarray(arr, dtype=np.uint8).tobytes()).hexdigest()


def _get_builtin_template_pixel_hashes() -> set[str]:
    """Compute pixel-content SHA-256 hashes of built-in starter frames (azure_fang / cangfeng)."""
    global _TEMPLATE_PIXEL_HASHES_CACHE
    if _TEMPLATE_PIXEL_HASHES_CACHE is not None:
        return _TEMPLATE_PIXEL_HASHES_CACHE

    hashes: set[str] = set()
    try:
        from .demo_generator import generate_cangfeng_assets
        from .project_io import resolve_base_rom

        rom_bytes = resolve_base_rom().read_bytes()
        bundle = generate_cangfeng_assets(rom_bytes)
        for arr in (bundle.get("frames") or {}).values():
            if np.any(arr > 0):
                hashes.add(_arr_pixel_hash(arr))
    except Exception:
        pass
    _TEMPLATE_PIXEL_HASHES_CACHE = hashes
    return hashes


def probe_runtime_backends(base_rom: str | Path | None = None) -> dict[str, Any]:
    """Inspect real local capabilities (Official ROM, Native Libretro Core, HD Client).

    BizHawk is permanently retired across all platforms; runtime verification uses pure-RAM
    windowless `native_libretro` (Genesis Plus GX) and native `yyh_hd.dll` / `libyyh_hd.dylib`.
    """
    from .mod_patcher import get_official_rom_status
    from .playtest import HD_DLL
    from .video_recorder import GENESIS_CORE_DLL

    rom_st = get_official_rom_status(base_rom)
    rom_ok = bool(rom_st.get("ok"))

    disable_native = os.environ.get("YYH_DISABLE_NATIVE_SCENARIO_RUNNER", "").strip() in ("1", "true", "yes")
    native_core_ok = (not disable_native) and GENESIS_CORE_DLL.is_file()
    hd_dll_ok = HD_DLL.is_file()

    # BizHawk is permanently retired — never probe, prefer, or launch EmuHawk.exe.
    bizhawk_ok = False

    missing_deps: list[str] = []
    if not rom_ok:
        missing_deps.append("official_rom")
    if not native_core_ok:
        missing_deps.append("native_libretro_core")
    if not hd_dll_ok:
        missing_deps.append("yyh_hd_dll")

    preferred_backend = "none"
    if rom_ok:
        if native_core_ok:
            preferred_backend = "native_libretro"
        elif hd_dll_ok:
            preferred_backend = "native_smoke"

    return {
        "rom_ok": rom_ok,
        "rom_crc32": rom_st.get("crc32"),
        "native_libretro_ok": native_core_ok,
        "native_libretro_path": str(GENESIS_CORE_DLL),
        "bizhawk_ok": bizhawk_ok,
        "bizhawk_retired": True,
        "bizhawk_exe_ok": False,
        "bizhawk_state_ok": False,
        "hd_smoke_ok": hd_dll_ok,
        "preferred_backend": preferred_backend,
        "missing_dependencies": missing_deps,
    }


def audit_content_integrity(
    pid: str,
    data: dict[str, Any],
    frames_dict: dict[str, np.ndarray],
    *,
    scope: str | None = None,
    base_rom_path: str | Path | None = None,
) -> dict[str, Any]:
    """Route-aware content integrity check that catches blank placeholders & renamed template copies."""
    is_vanilla = data.get("project_kind") == "vanilla_mod" and data.get("vanilla_slot") is not None
    eff_scope = scope or ("vanilla_skill_mod" if is_vanilla else "original_full")
    issues: list[str] = []
    warnings: list[str] = []
    details: dict[str, Any] = {"scope": eff_scope}

    if is_vanilla:
        from .vanilla_decoder import get_vanilla_fighter_bundle

        vslot = int(data["vanilla_slot"])
        changed_sections: list[str] = []
        changed_anims: list[str] = []
        try:
            vb = get_vanilla_fighter_bundle(vslot, base_rom_path=str(base_rom_path) if base_rom_path else None)
            if data.get("physics") and data.get("physics") != vb.get("physics"):
                changed_sections.append("physics")
            if data.get("palettes") and data.get("palettes") != vb.get("palettes"):
                changed_sections.append("palettes")
            if data.get("hitboxes") and data.get("hitboxes") != vb.get("hitboxes"):
                changed_sections.append("hitboxes")
            orig_anims = vb.get("animations") or {}
            for aid, kfs in (data.get("animations") or {}).items():
                if orig_anims.get(aid) != kfs:
                    changed_anims.append(str(aid))
            if changed_anims:
                changed_sections.append("animations")
            nmo = data.get("native_move_overrides") or {}
            if (nmo.get("moves") or {}) or (nmo.get("fx_hitboxes") or {}):
                changed_sections.append("native_move_overrides")
        except Exception as exc:
            warnings.append(f"无法读取原版基准对照: {exc}")

        smode = str(data.get("vanilla_skill_mode") or "hybrid").lower()
        skills = data.get("skills") or {}
        enabled_skills = [k for k, v in skills.items() if isinstance(v, dict) and v.get("enabled", True)]
        if smode != "vanilla" and enabled_skills:
            changed_sections.append("custom_skills")

        details.update({
            "vanilla_slot": vslot,
            "vanilla_skill_mode": smode,
            "changed_sections": changed_sections,
            "changed_animations": changed_anims[:30],
            "all_changed_animations": sorted(int(a) for a in changed_anims if str(a).isdigit()),
            "enabled_custom_skills": enabled_skills,
        })
        if not changed_sections:
            warnings.append("no_modifications_yet: 当前工程与原版角色基准完全一致，尚未做出实际改动")
        return {
            "status": "pass",
            "route": "vanilla_tuning" if smode == "vanilla" else "vanilla_skill_mod",
            "issues": issues,
            "warnings": warnings,
            "details": details,
            "next_actions": ["在动画/技能/物理面板调整目标项并运行对照验证"] if not changed_sections else [],
        }

    # Original character: trace catalog animations -> keyframes -> hb_slot -> meta_slot -> slot_to_frame -> decoded pixels!
    slot_map: dict[str, str] = data.get("slot_to_frame") or {}
    hbs: list[dict[str, Any]] = data.get("hitboxes") or []
    anims: dict[str, Any] = data.get("animations") or {}

    used_frame_names: set[str] = set()
    used_pixel_hashes: dict[str, str] = {}
    empty_used_frames: list[str] = []
    missing_used_frames: list[str] = []

    core_anim_ids = ("0", "5", "6", "128", "130", "32", "184")
    core_hashes: set[str] = set()

    for aid_s, flist in anims.items():
        if not isinstance(flist, list):
            continue
        for fr in flist:
            if not isinstance(fr, dict):
                continue
            hbi = int(fr.get("hb_slot", 0))
            ms = hbs[hbi].get("meta_slot", hbi) if 0 <= hbi < len(hbs) else hbi
            fn = slot_map.get(str(ms))
            if not fn:
                continue
            used_frame_names.add(fn)
            if fn not in frames_dict:
                if fn not in missing_used_frames:
                    missing_used_frames.append(fn)
                continue
            arr = frames_dict[fn]
            if not np.any(arr > 0):
                if fn not in empty_used_frames:
                    empty_used_frames.append(fn)
                continue
            ph = used_pixel_hashes.get(fn)
            if ph is None:
                ph = _arr_pixel_hash(arr)
                used_pixel_hashes[fn] = ph
            if str(aid_s) in core_anim_ids:
                core_hashes.add(ph)

    unique_hashes = set(used_pixel_hashes.values())
    tpl_hashes = _get_builtin_template_pixel_hashes()
    is_builtin_demo = pid == "azure_fang"
    template_matched_frames = [fn for fn, ph in used_pixel_hashes.items() if ph in tpl_hashes]
    template_ratio = len(template_matched_frames) / float(max(1, len(used_pixel_hashes)))

    # Check untouched demo skills
    _demo_skill_names = {"苍锋连斩", "灵光波", "空裂连弹", "天降雷柱", "瞬影双箭", "苍灵融合", "苍岚乱舞"}
    skills_cfg = data.get("skills") or {}
    enabled_skills = [k for k, v in skills_cfg.items() if isinstance(v, dict) and v.get("enabled", True)]
    untouched_demo_skills = [
        k for k in enabled_skills if str((skills_cfg.get(k) or {}).get("name", "")).strip() in _demo_skill_names
    ]

    details.update({
        "used_frame_names_count": len(used_frame_names),
        "unique_pixel_poses": len(unique_hashes),
        "core_unique_pixel_poses": len(core_hashes),
        "empty_used_frames": empty_used_frames[:10],
        "missing_used_frames": missing_used_frames[:10],
        "template_matched_count": len(template_matched_frames),
        "template_matched_ratio": round(template_ratio, 3),
        "template_matched_sample": sorted(template_matched_frames)[:10],
        "untouched_demo_skills": untouched_demo_skills,
        "is_builtin_example": is_builtin_demo,
    })

    next_actions: list[str] = []
    if missing_used_frames:
        issues.append(f"missing_bound_frames: 有 {len(missing_used_frames)} 个动作引用了缺失帧 ({', '.join(missing_used_frames[:4])})")
    if len(unique_hashes) <= 1:
        issues.append("placeholder_body_only: 全部动作均共用同 1 张占位像素图（不能当作完成角色，仅可保存或导出草稿）")
        next_actions.append("先产出待机、行走、重击、受击、招牌技 5 组独立动作小样并绑定对应槽位")
    elif eff_scope == "original_full" and len(unique_hashes) < 5:
        issues.append(f"insufficient_unique_poses: 当前仅包含 {len(unique_hashes)} 张不重复姿势图，尚未满足核心动作小样")
        next_actions.append("补齐待机/行走/攻防/受击独立动作帧")

    if not is_builtin_demo and tpl_hashes and len(used_pixel_hashes) > 0:
        if eff_scope == "original_full" and template_ratio >= 0.5:
            issues.append(
                f"template_asset_reuse: 检测到 {len(template_matched_frames)}/{len(used_pixel_hashes)} 个使用帧与官方示例模板像素完全一致"
                "（即使重命名文件也会按像素指纹识别；请区分「示例体验 / 模板改编 / 完整原创」）"
            )
            next_actions.append("用原创像素帧替换示例模板帧，或显式将验收范围标记为草稿/改编")
        elif template_matched_frames:
            warnings.append(
                f"检测到 {len(template_matched_frames)} 个槽位仍在使用示例模板像素 ({', '.join(sorted(template_matched_frames)[:4])})"
            )

    if not is_builtin_demo and untouched_demo_skills:
        warnings.append(f"仍有 {len(untouched_demo_skills)} 个启用技能保留默认示例名称 ({', '.join(untouched_demo_skills[:4])})")

    if is_builtin_demo:
        # Built-in reference example is valid as example, clearly labeled
        status = "fail" if (missing_used_frames or len(unique_hashes) <= 1) else "pass"
        details["classification"] = "builtin_example"
    elif issues:
        status = "fail"
        details["classification"] = "placeholder_or_template"
    else:
        status = "pass"
        details["classification"] = "original" if not template_matched_frames else "adaptation"

    return {
        "status": status,
        "route": eff_scope,
        "issues": issues,
        "warnings": warnings,
        "details": details,
        "next_actions": next_actions,
    }


def aggregate_acceptance_report(
    *,
    project_id: str,
    revision: str,
    run_id: str | None = None,
    scope: str = "fighter",
    technical: dict[str, Any],
    content: dict[str, Any],
    planned_cases: list[dict[str, Any]],
    case_results: list[dict[str, Any]] | None,
    backend: str = "none",
    engine_completed: bool = False,
    runtime_reason: str = "",
    missing_dependencies: list[str] | None = None,
    review: dict[str, Any] | None = None,
    delivery: dict[str, Any] | None = None,
    smoke_only: bool = False,
    coverage: dict[str, Any] | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Reconcile planned case_ids against returned results and build the unified honest acceptance report."""
    rid = run_id or f"run_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    static_ok = str(technical.get("status")) == "pass"
    content_status = str(content.get("status") or "fail")
    content_ok = content_status in ("pass", "not_applicable")

    planned_order: list[str] = []
    planned_map: dict[str, dict[str, Any]] = {}
    for idx, pc in enumerate(planned_cases or []):
        cid = str(pc.get("case_id") or pc.get("name") or f"case_{idx + 1}")
        planned_order.append(cid)
        planned_map[cid] = {**pc, "case_id": cid, "required": bool(pc.get("required", True))}

    required_ids = [cid for cid in planned_order if planned_map[cid].get("required", True)]
    planned_count = len(planned_order)

    results_list = list(case_results) if isinstance(case_results, list) else []
    missing_ids: list[str] = []
    duplicate_ids: list[str] = []
    unknown_ids: list[str] = []
    revision_mismatch_ids: list[str] = []

    by_id: dict[str, dict[str, Any]] = {}
    for res in results_list:
        cid = str(res.get("case_id") or res.get("scenario") or res.get("name") or "")
        if not cid or cid not in planned_map:
            unknown_ids.append(cid or "<empty>")
            continue
        if cid in by_id:
            duplicate_ids.append(cid)
            continue
        res_rev = res.get("revision")
        if res_rev and revision and str(res_rev) != str(revision):
            revision_mismatch_ids.append(cid)
        by_id[cid] = res

    for cid in required_ids:
        if cid not in by_id:
            missing_ids.append(cid)

    # Assemble ordered per-case list matched strictly by case_id (never positional guesswork!)
    ordered_moves: list[dict[str, Any]] = []
    any_crashed = False
    passed_cnt = 0
    failed_cnt = 0
    inconclusive_cnt = 0
    not_run_cnt = 0
    executed_cnt = 0

    for cid in planned_order:
        pc = planned_map[cid]
        res = by_id.get(cid)
        if res is None:
            if results_list or engine_completed:
                not_run_cnt += 1
                ordered_moves.append({
                    "case_id": cid,
                    "scenario": pc.get("name") or cid,
                    "category": pc.get("category") or "modified_target",
                    "skill_name": pc.get("skill_name") or pc.get("name") or cid,
                    "input": pc.get("p1_input"),
                    "status": "not_run",
                    "passed": False,
                    "crashed": False,
                    "reason": "未返回该用例的执行结果",
                })
            continue
        st = str(res.get("status") or ("pass" if (res.get("passed") and not bool(res.get("crashed"))) else "fail"))
        if st != "not_run":
            executed_cnt += 1
        else:
            not_run_cnt += 1
        crashed = bool(res.get("crashed"))
        if crashed:
            any_crashed = True
        if cid in revision_mismatch_ids:
            st = "stale"
        passed = (st == "pass") and bool(res.get("passed", True)) and not crashed
        if passed:
            passed_cnt += 1
        elif st in ("inconclusive", "precondition_unmet", "not_applicable", "stale", "not_run"):
            if st != "not_run":
                inconclusive_cnt += 1
        else:
            failed_cnt += 1
        ordered_moves.append({
            **res,
            "case_id": cid,
            "scenario": res.get("scenario") or pc.get("name") or cid,
            "category": res.get("category") or pc.get("category") or "modified_target",
            "skill_name": res.get("skill_name") or pc.get("skill_name") or pc.get("name") or cid,
            "input": res.get("input") if res.get("input") is not None else pc.get("p1_input"),
            "status": "pass" if passed else st,
            "passed": passed,
            "crashed": crashed,
        })

    # Determine runtime status & strict flags
    is_not_run = (not engine_completed) or backend in ("none", "skipped_by_user") or smoke_only
    if is_not_run:
        runtime_status = "not_run"
        emulator_ok = False
        all_moves_passed = False
        reason = runtime_reason or (
            "本机仅完成启动检查，逐招未测" if smoke_only else (
                "用户选择仅运行静态技术检查" if backend == "skipped_by_user" else "缺少逐招实机运行后端"
            )
        )
    else:
        emulator_ok = not any_crashed
        id_integrity_ok = not missing_ids and not duplicate_ids and not unknown_ids and not revision_mismatch_ids
        all_required_passed = (
            len(required_ids) > 0
            and id_integrity_ok
            and all(
                (cid in by_id)
                and not bool(by_id[cid].get("crashed"))
                and bool(by_id[cid].get("passed"))
                and str(by_id[cid].get("status", "pass")) == "pass"
                for cid in required_ids
            )
        )
        cov_ok = bool((coverage or {}).get("covers_all_changes", True))
        all_moves_passed = bool(all_required_passed and cov_ok)
        if all_moves_passed and not any_crashed:
            runtime_status = "pass"
            reason = f"已完成 {executed_cnt}/{planned_count} 项场景验证，全部符合预期"
        elif any_crashed or failed_cnt > 0:
            runtime_status = "fail"
            parts = []
            if any_crashed:
                parts.append("发生 68000 异常崩溃")
            if failed_cnt > 0:
                parts.append(f"{failed_cnt} 项场景未通过")
            if not_run_cnt > 0:
                parts.append(f"{not_run_cnt} 项需手动验证或未运行")
            if not cov_ok:
                uncov = (coverage or {}).get("uncovered_changed_anims") or []
                parts.append(f"存在未覆盖的已修改动作: {uncov}")
            if missing_ids:
                parts.append(f"缺失用例: {', '.join(missing_ids[:5])}")
            if duplicate_ids:
                parts.append(f"重复用例: {', '.join(duplicate_ids[:5])}")
            if unknown_ids:
                parts.append(f"未知用例: {', '.join(unknown_ids[:5])}")
            if revision_mismatch_ids:
                parts.append(f"版本不匹配: {', '.join(revision_mismatch_ids[:5])}")
            reason = "；".join(parts) or "运行验证未通过"
        else:
            runtime_status = "inconclusive"
            parts = []
            if not_run_cnt > 0:
                parts.append(f"{not_run_cnt} 项修改动作尚无自动输入映射，需手动实机验证")
            if not cov_ok:
                uncov = (coverage or {}).get("uncovered_changed_anims") or []
                parts.append(f"仅为局部验收，尚有未覆盖修改动作: {uncov}")
            if missing_ids:
                parts.append(f"缺失用例: {', '.join(missing_ids[:5])}")
            if duplicate_ids:
                parts.append(f"重复用例: {', '.join(duplicate_ids[:5])}")
            if unknown_ids:
                parts.append(f"未知用例: {', '.join(unknown_ids[:5])}")
            if revision_mismatch_ids:
                parts.append(f"版本不匹配: {', '.join(revision_mismatch_ids[:5])}")
            if inconclusive_cnt > 0:
                parts.append(f"{inconclusive_cnt} 项场景证据不足或前置未满足")
            if planned_count == 0:
                parts.append("本轮未生成有效测试场景")
            reason = "；".join(parts) or "运行结果证据不足"

    overall_ok = bool(static_ok and content_ok and emulator_ok and all_moves_passed)
    bizhawk_skipped = backend != "bizhawk" or not engine_completed

    next_actions: list[str] = []
    if not static_ok:
        next_actions.append("先修复技术检查阻断项或 Skill-Forge 硬件错误")
    if not content_ok:
        next_actions.extend(content.get("next_actions") or ["补齐内容完整性检查指出的占位/模板问题"])
    if runtime_status == "not_run":
        next_actions.extend(["查看未测项", "打开练习场手动试玩", "复制修复或测试任务给 Agent"])
    elif runtime_status in ("fail", "inconclusive"):
        next_actions.extend(["查看失败/证据不足的用例详情", "复制定向修复任务给 Agent"])

    review_block = dict(review) if isinstance(review, dict) else {"status": "pending"}
    review_block.setdefault("status", "pending")
    delivery_block = dict(delivery) if isinstance(delivery, dict) else {
        "exported": False,
        "installed": False,
        "activated": False,
        "sha256": None,
        "verified_readback": False,
    }

    report: dict[str, Any] = {
        "project_id": project_id,
        "revision": revision,
        "run_id": rid,
        "scope": scope,
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "stale": False,
        "technical": technical,
        "content": content,
        "runtime": {
            "backend": backend,
            "status": runtime_status,
            "planned": planned_count,
            "required": len(required_ids),
            "executed": executed_cnt,
            "passed": passed_cnt,
            "failed": failed_cnt,
            "inconclusive": inconclusive_cnt,
            "not_run": not_run_cnt,
            "reason": reason,
            "smoke_only": bool(smoke_only),
            "coverage": coverage or {
                "report_scope": scope,
                "covers_all_changes": True,
                "uncovered_changed_anims": [],
            },
            "missing_dependencies": list(missing_dependencies or []),
            "missing_case_ids": missing_ids,
            "duplicate_case_ids": duplicate_ids,
            "unknown_case_ids": unknown_ids,
            "revision_mismatch_ids": revision_mismatch_ids,
            "next_actions": next_actions,
        },
        "review": review_block,
        "delivery": delivery_block,
        # Backward-compatible top-level flags (STRICT honest semantics!)
        "static_ok": static_ok,
        "ok": overall_ok,
        "emulator_ok": emulator_ok,
        "all_moves_passed": all_moves_passed,
        "bizhawk_skipped": bizhawk_skipped,
        "moves": ordered_moves,
    }
    if extra:
        for k, v in extra.items():
            if k not in report:
                report[k] = v
    return report
