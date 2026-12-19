# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Multi-Scenario Headless BizHawk Automated Verification & Screenshot Harness (v1.9).

100% Compliant Zero-Modified-ROM Verification Engine for AI Agents & Creators:
  - Exports any Original Character OR Vanilla Fighter Mod (`slot 0..10`) to an ephemeral `.yyhchar`
    and compiles a volatile `.yyhpatch` delta strictly in RAM (`MD CART`) on top of the player's
    CRC32-verified Official Mega Drive ROM (ZERO `.md` files ever modified or written to disk!).
  - Runs 1..12 declarative combat scenarios in a single BizHawk boot (normal combos, ground/air
    specials, Red-HP supers, Skill-Forge multi-ball spreads, 2P-vs-1P Spirit Mirror Reflect /
    Counter stances, and Vanilla Hybrid native-move preservation checks!).
  - Returns exact 68000 RAM telemetry (states, anims, `$4C` tags, simultaneous sub-objects with
    coords/velocities/ROM banks/CRAM lines/pairwise separation, HP/SP deltas, hit-drop counts,
    reflection detection, Z80 Bank 0x2E00 voice frames, crash PC) + saved PNG screenshot paths
    ready for multimodal Vision Agents (`read_file`).
"""
from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .m68k_parametric import SKILL_ORDER, normalize_skills_commands
from .mod_patcher import (
    ROM_FIGHTER_SLOTS,
    build_multi_mod_runtime_patch,
    build_runtime_mod_patch_from_yyhchar,
    verify_official_rom,
)
from .native_skills import NATIVE_MOVE_SPECS, _infer_native_override_cmd
from .playtest import (
    BUILD_STATE,
    EMU_EXE,
    _build_training_config,
    _stage_unmodified_official_rom_ascii,
)
from .project_io import export_yyhchar_bytes, load_project_json, project_dir

_VALID_BUTTONS = {"Up", "Down", "Left", "Right", "A", "B", "C", "X", "Y", "Z", "Start", "Mode"}


def _dir_steps(motion: str, fk: str, bk: str) -> list[dict[str, bool]]:
    """Map motion IDs into directional input sequences (held 2f/step, ending with standalone final dir)."""
    table: dict[str, list[dict[str, bool]]] = {
        "236":    [{"Down": True}, {"Down": True, fk: True}, {fk: True}],
        "632":    [{fk: True}, {"Down": True, fk: True}, {"Down": True}],
        "214":    [{"Down": True}, {"Down": True, bk: True}, {bk: True}],
        "22":     [{"Down": True}, {}, {"Down": True}],
        "28":     [{"Down": True}, {"Up": True}],
        "88":     [{"Up": True}, {}, {"Up": True}],
        "33":     [{"Down": True, fk: True}, {}, {"Down": True, fk: True}],
        "46":     [{bk: True}, {fk: True}],
        "64":     [{fk: True}, {bk: True}],
        "626":    [{fk: True}, {"Down": True}, {fk: True}],
        "262":    [{"Down": True}, {fk: True}, {"Down": True}],
        "226":    [{"Down": True}, {}, {"Down": True}, {fk: True}],
        "622":    [{fk: True}, {"Down": True}, {}, {"Down": True}],
        "268":    [{"Down": True}, {fk: True}, {"Up": True}],
        "628":    [{fk: True}, {"Down": True}, {"Up": True}],
        "269":    [{"Down": True}, {fk: True}, {"Up": True, fk: True}],
        "426":    [{bk: True}, {"Down": True}, {fk: True}],
        "624":    [{fk: True}, {"Down": True}, {bk: True}],
        "2626":   [{"Down": True}, {fk: True}, {"Down": True}, {fk: True}],
        "6262":   [{fk: True}, {"Down": True}, {fk: True}, {"Down": True}],
        "236236": [{"Down": True}, {"Down": True, fk: True}, {fk: True}, {"Down": True}, {"Down": True, fk: True}, {fk: True}],
    }
    raw = table.get(motion)
    if not raw:
        return []
    out: list[dict[str, bool]] = []
    for st in raw:
        # Hold each directional step 2 frames so Treasure's 68000 input pipeline latches cleanly
        out.append(dict(st))
        out.append(dict(st))
    return out


def _compile_single_token(token: str, *, facing_left: bool = False) -> list[dict[str, bool]]:
    tok = token.strip()
    if not tok or tok.lower() in ("none", "idle", "noop"):
        return []

    fk = "Left" if facing_left else "Right"
    bk = "Right" if facing_left else "Left"
    lo = tok.lower()

    # wait:N
    m_wait = re.fullmatch(r"wait:(\d+)", lo)
    if m_wait:
        return [{} for _ in range(min(300, int(m_wait.group(1))))]

    # guard:N (hold C — Yu Yu Hakusho MD's dedicated Guard button — to block incoming attacks/beams!)
    m_grd = re.fullmatch(r"guard:(\d+)", lo)
    if m_grd:
        return [{"C": True} for _ in range(min(360, int(m_grd.group(1))))]

    # Simple movement macros
    if lo == "dash":
        return [{fk: True}, {fk: True}, {}, {}, {fk: True}, {fk: True}, {fk: True}, {fk: True}]
    if lo == "backdash":
        return [{bk: True}, {bk: True}, {}, {}, {bk: True}, {bk: True}]
    if lo == "jump":
        return [{"Up": True}, {"Up": True}, {"Up": True}, {"Up": True}]

    # Simultaneous A+B
    if lo in ("ab", "a+b"):
        return [{}, {}, {"A": True, "B": True}, {"A": True, "B": True}, {"A": True, "B": True}]

    # Mash: mash:B / mash:A / mash:A/B
    if lo.startswith("mash"):
        btn = "A" if lo.endswith("a") else "B"
        return [{btn: True} if (i % 2 == 0) else {} for i in range(18)]

    # Air prefix: jump+...
    if lo.startswith("jump+"):
        rest = tok[5:]
        air_prefix = [{"Up": True, fk: True}, {"Up": True}, {"Up": True}, {}, {}, {}, {}, {}, {}]
        return air_prefix + _compile_single_token(rest, facing_left=facing_left)

    # Optional charge-hold suffix: e.g. 236+A_hold14 or 236+A_hold120
    hold_extra = 0
    m_hold = re.search(r"_hold(\d+)$", tok, flags=re.IGNORECASE)
    if m_hold:
        hold_extra = min(240, int(m_hold.group(1)))
        tok = tok[: m_hold.start()]
        lo = tok.lower()

    # Charge [↓]↑ + btn
    if lo.startswith("charge_28"):
        btn = "A" if "+a" in lo else ("C" if "+c" in lo else "B")
        seq = [{"Down": True} for _ in range(34)]
        seq += [{"Up": True, btn: True}, {"Up": True, btn: True}, {"Up": True, btn: True}]
        if hold_extra > 0:
            seq += [{btn: True} for _ in range(hold_extra)]
        return seq

    # Normal attacks: 5B, 5A, 6B, 6A, 2B, 2A, 4B, 4A, 8B, 8A, C
    m_norm = re.fullmatch(r"([24568]?)([abc])", lo)
    if m_norm:
        d_ch, b_ch = m_norm.group(1), m_norm.group(2).upper()
        d_map = {"": {}, "5": {}, "6": {fk: True}, "4": {bk: True}, "2": {"Down": True}, "8": {"Up": True}}
        frame = dict(d_map[d_ch])
        frame[b_ch] = True
        seq = [dict(frame), dict(frame), dict(frame)]
        if hold_extra > 0:
            seq += [{b_ch: True} for _ in range(hold_extra)]
        return seq

    # Standard motion+button: e.g. 236+A, 632+B, 22+C, 226+B, 2626+A, 236+A/B/C
    if "+" in tok:
        mot_s, btn_s = tok.split("+", 1)
        mot = mot_s.strip().lower()
        btn_u = btn_s.strip().upper()
        if btn_u in ("A/B", "A/B/C"):
            btn = "B"
        elif btn_u in ("A", "B", "C"):
            btn = btn_u
        else:
            btn = "B"
        steps = _dir_steps(mot, fk, bk)
        if steps:
            last = dict(steps[-1])
            last[btn] = True
            seq = list(steps) + [dict(last), dict(last), dict(last)]
            if hold_extra > 0:
                seq += [{btn: True} for _ in range(hold_extra)]
            return seq

    raise ValueError(f"无法解析 BizHawk 测试输入宏: {token!r}")


def compile_input_macro(spec: str | list[dict[str, Any]] | None, *, facing_left: bool = False) -> list[dict[str, bool]]:
    """Compile a declarative input string (chainable via `;`), raw frame list, OR `{frames, buttons}` step list."""
    if spec is None:
        return []
    if isinstance(spec, list):
        out: list[dict[str, bool]] = []
        for fr in spec:
            if isinstance(fr, dict) and "frames" in fr and "buttons" in fr:
                cnt = max(0, min(300, int(fr.get("frames", 0))))
                btns = {str(b): True for b in (fr.get("buttons") or []) if str(b) in _VALID_BUTTONS}
                for _ in range(cnt):
                    out.append(dict(btns))
            elif isinstance(fr, dict):
                out.append({k: bool(v) for k, v in fr.items() if k in _VALID_BUTTONS and v})
            else:
                out.append({})
        return out
    seq: list[dict[str, bool]] = []
    for part in str(spec).split(";"):
        seq.extend(_compile_single_token(part, facing_left=facing_left))
    return seq


def _skill_to_macro_str(skill_key: str, sk: dict[str, Any]) -> str:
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


def build_default_scenarios(proj: dict[str, Any]) -> list[dict[str, Any]]:
    """Auto-generate a practical multi-scenario BizHawk test suite directly from `character.json`."""
    is_vanilla = proj.get("project_kind") == "vanilla_mod" and proj.get("vanilla_slot") is not None
    smode = str(proj.get("vanilla_skill_mode", "hybrid")).lower() if is_vanilla else "replace"
    skills = normalize_skills_commands(proj.get("skills", {}))
    scenarios: list[dict[str, Any]] = []

    # 1. Test enabled custom / Skill-Forge slots (up to 4)
    if (not is_vanilla) or smode in ("hybrid", "replace"):
        for k in SKILL_ORDER:
            sk = skills[k]
            if not sk.get("enabled", True):
                continue
            is_sup = bool(sk.get("require_low_hp", False))
            beh = sk.get("behavior", "")
            is_reflect = (
                beh == "custom_script"
                and isinstance(sk.get("script"), dict)
                and any(
                    a.get("op") == "reflect_projectiles"
                    for r in (sk["script"].get("rules") or [])
                    for a in (r.get("actions") or [])
                )
            )
            sc: dict[str, Any] = {
                "name": f"skill_{k}",
                "distance": 205 if is_reflect or beh in ("projectile_beam", "custom_script") else 135,
                "p1_hp": 80 if is_sup else 223,
                "p1_sp": 223,
                "p2_hp": 223,
                "p2_sp": 223,
                "p1_input": _skill_to_macro_str(k, sk),
                "observe_frames": 135 if is_reflect else 95,
            }
            if is_reflect:
                sc["p2_input"] = "236+A_hold14"
                sc["p1_trigger_on_p2_proj_dist"] = 120
            scenarios.append(sc)
            if len(scenarios) >= 4:
                break

    # 2. For Vanilla Mods, verify at least 1 un-overridden native move still works!
    if is_vanilla:
        vslot = int(proj["vanilla_slot"])
        overridden_mots = {
            skills[k]["cmd_motion"]
            for k in SKILL_ORDER
            if smode != "vanilla" and k != "air_barrage" and skills[k].get("enabled", True)
        }
        for mv in NATIVE_MOVE_SPECS.get(vslot, []):
            if mv.get("is_air"):
                continue
            ov_m, ov_b = _infer_native_override_cmd(mv.get("input", ""), False)
            if not ov_m or ov_m in overridden_mots:
                continue
            is_sup = bool(mv.get("is_super"))
            pick_btn = "B" if ov_b in ("A/B", "A/B/C", "B") else (ov_b or "B")
            macro = "AB" if ov_m == "ab" else (f"mash:{pick_btn}" if ov_m == "mash" else f"{ov_m}+{pick_btn}")
            scenarios.append({
                "name": f"native_{mv['id']}",
                "distance": 150,
                "p1_hp": 80 if is_sup else 223,
                "p1_sp": 223,
                "p2_hp": 223,
                "p2_sp": 223,
                "p1_input": macro,
                "observe_frames": 85,
            })
            break
    else:
        # Original fighter: also verify basic melee normal 5B -> 5A
        scenarios.append({
            "name": "basic_normals_5b_5a",
            "distance": 62,
            "p1_hp": 223,
            "p1_sp": 223,
            "p2_hp": 223,
            "p2_sp": 223,
            "p1_input": "5B;wait:16;5A",
            "observe_frames": 75,
        })

    if not scenarios:
        scenarios.append({
            "name": "idle_and_5a",
            "distance": 68,
            "p1_hp": 223,
            "p1_sp": 223,
            "p2_hp": 223,
            "p2_sp": 223,
            "p1_input": "5A",
            "observe_frames": 70,
        })
    return scenarios


def _lua_frame_table(frames: list[dict[str, bool]]) -> str:
    items = []
    for fr in frames:
        if not fr:
            items.append("{}")
        else:
            kv = ",".join(f"{k}=true" for k in sorted(fr.keys()))
            items.append("{" + kv + "}")
    return "{" + ",".join(items) + "}"


def _sanitize_slug(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_-]+", "_", str(name or "sc")).strip("_")
    return s[:40] or "sc"


def run_bizhawk_scenarios(
    pid: str,
    *,
    scenarios: list[dict[str, Any]] | None = None,
    opponent_slot: int | None = None,
    opponent_mod_id: str | None = None,
    screenshot_dir: str | Path | None = None,
    base_rom: str | Path | None = None,
    timeout_sec: int = 120,
    vanilla_baseline: bool = False,
) -> dict[str, Any]:
    """Retired legacy entrypoint — BizHawk is permanently disabled across YYH Mod Studio."""
    raise RuntimeError(
        "BizHawk 后端已彻底停用：不再启动 EmuHawk.exe。请改用纯内存无窗口原生核 native_libretro"
        "（POST /api/v1/projects/{pid}/native-test 或 /auto-acceptance）。"
    )

    proj = load_project_json(pid)
    rom_info = verify_official_rom(base_rom)
    is_vanilla = proj.get("project_kind") == "vanilla_mod" and proj.get("vanilla_slot") is not None
    p1_slot = int(proj["vanilla_slot"]) if is_vanilla else 3
    p1_rom_idx = ROM_FIGHTER_SLOTS[p1_slot]["rom_idx"]

    opp_proj: dict[str, Any] | None = None
    if opponent_mod_id:
        opp_proj = load_project_json(opponent_mod_id)
        opp_is_vanilla = opp_proj.get("project_kind") == "vanilla_mod" and opp_proj.get("vanilla_slot") is not None
        if opp_is_vanilla:
            opp_slot = int(opp_proj["vanilla_slot"])
        else:
            opp_slot = 1 if p1_slot == 3 else 3
        if opp_slot == p1_slot:
            raise ValueError(f"P1 ({pid}) 与 P2 对手 Mod ({opponent_mod_id}) 占用了相同的原版槽位 slot={p1_slot}，请更换不同槽位角色！")
    elif opponent_slot is None:
        # Default opponent: Yusuke (slot 3, has classic Rei-Gun for reflect tests!), or Kurama if P1 is Yusuke
        opp_slot = 1 if p1_slot == 3 else 3
    else:
        opp_slot = max(0, min(10, int(opponent_slot)))
    p2_rom_idx = ROM_FIGHTER_SLOTS[opp_slot]["rom_idx"]

    raw_scenarios = scenarios if (isinstance(scenarios, list) and len(scenarios) > 0) else build_default_scenarios(proj)
    batch_limit = 12
    if len(raw_scenarios) > batch_limit:
        merged_scenarios: list[dict[str, Any]] = []
        any_crashed_all = False
        total_z80_all = 0
        last_res: dict[str, Any] | None = None
        for b_idx in range(0, len(raw_scenarios), batch_limit):
            chunk = raw_scenarios[b_idx : b_idx + batch_limit]
            sub_shot = (
                (Path(screenshot_dir).resolve() / f"batch_{b_idx // batch_limit + 1:02d}")
                if screenshot_dir is not None
                else (project_dir(pid) / "build" / "bizhawk_shots" / f"batch_{b_idx // batch_limit + 1:02d}").resolve()
            )
            sub_res = run_bizhawk_scenarios(
                pid,
                scenarios=chunk,
                opponent_slot=opponent_slot,
                opponent_mod_id=opponent_mod_id,
                screenshot_dir=sub_shot,
                base_rom=base_rom,
                timeout_sec=timeout_sec,
                vanilla_baseline=vanilla_baseline,
            )
            last_res = sub_res
            if sub_res.get("crashed"):
                any_crashed_all = True
            total_z80_all += int(sub_res.get("total_z80_voice_frames", 0))
            merged_scenarios.extend(sub_res.get("scenarios") or [])
        assert last_res is not None
        return {
            **last_res,
            "ok": not any_crashed_all,
            "crashed": any_crashed_all,
            "total_z80_voice_frames": total_z80_all,
            "batch_count": (len(raw_scenarios) + batch_limit - 1) // batch_limit,
            "scenarios": merged_scenarios,
        }

    # Screenshot directory (persisted so caller / Vision Agents can `read_file` PNGs!)
    if screenshot_dir is not None:
        shot_root = Path(screenshot_dir).resolve()
    else:
        shot_root = (project_dir(pid) / "build" / "bizhawk_shots").resolve()
    shot_root.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix=f"yyh_bh_{pid}_") as td:
        stage_dir = Path(td)
        patch_path_lua = ""
        patch_rep: dict[str, Any] = {"patch_bytes": 0, "engine_bytes": 0, "zero_rom_modified_on_disk": True}
        if not vanilla_baseline:
            pkg_path = stage_dir / f"{pid}.yyhchar"
            pkg_path.write_bytes(export_yyhchar_bytes(pid))
            patch_path = stage_dir / f"{pid}.yyhpatch"
            if opponent_mod_id:
                opp_pkg_path = stage_dir / f"{opponent_mod_id}.yyhchar"
                opp_pkg_path.write_bytes(export_yyhchar_bytes(opponent_mod_id))
                _, patch_rep = build_multi_mod_runtime_patch(
                    [(p1_slot, pkg_path), (opp_slot, opp_pkg_path)],
                    out_patch_path=patch_path,
                    base_rom_path=rom_info["path"],
                )
                if patch_rep.get("expanded_4mb"):
                    raise RuntimeError(
                        f"双 Mod ({pid} + {opponent_mod_id}) 补丁需要 4MB 扩展空间，超出 BizHawk 3MB MD CART 内存域上限！"
                        "请使用原生核录屏 API `record_showcase_video()` 或 HD-2D 启动器进行 4MB 多 Mod 实机验证。"
                    )
            else:
                _, patch_rep = build_runtime_mod_patch_from_yyhchar(
                    pkg_path,
                    out_patch_path=patch_path,
                    base_rom_path=rom_info["path"],
                )
            patch_path_lua = patch_path.as_posix()
        official_ascii_rom = _stage_unmodified_official_rom_ascii(rom_info)
        stage_state = stage_dir / "build_2p.state"
        clean_state = stage_dir / "clean_battle_ready.state"
        shutil.copy2(BUILD_STATE, stage_state)
        cfg_path = _build_training_config(stage_dir, sound_on=False)
        res_json = stage_dir / "harness_result.json"

        # Compile each scenario into Lua config records
        lua_sc_entries: list[str] = []
        sc_meta: list[dict[str, Any]] = []
        for idx, sc in enumerate(raw_scenarios):
            sname = _sanitize_slug(sc.get("name") or f"scenario_{idx + 1}")
            dist = max(36, min(260, int(sc.get("distance", 160))))
            p1_hp = max(1, min(223, int(sc.get("p1_hp", 223))))
            p1_sp = max(0, min(223, int(sc.get("p1_sp", 223))))
            p2_hp = max(1, min(223, int(sc.get("p2_hp", 223))))
            p2_sp = max(0, min(223, int(sc.get("p2_sp", 223))))
            obs = max(20, min(480, int(sc.get("observe_frames", 95))))
            p1_delay = max(0, min(180, int(sc.get("p1_delay", 0))))
            trig_dist = sc.get("p1_trigger_on_p2_proj_dist")
            trig_dist_i = int(trig_dist) if trig_dist is not None else -1

            p1_seq = compile_input_macro(
                sc.get("p1_input_sequence") if sc.get("p1_input_sequence") is not None else sc.get("p1_input"),
                facing_left=False,
            )
            p2_seq = compile_input_macro(
                sc.get("p2_input_sequence") if sc.get("p2_input_sequence") is not None else sc.get("p2_input"),
                facing_left=True,
            )

            s_active = (shot_root / f"{idx + 1:02d}_{sname}_1_active.png").as_posix()
            s_mid = (shot_root / f"{idx + 1:02d}_{sname}_2_mid.png").as_posix()
            s_hit = (shot_root / f"{idx + 1:02d}_{sname}_3_hit.png").as_posix()
            # Clean any stale screenshot from prior runs
            for sp in (s_active, s_mid, s_hit):
                p_old = Path(sp)
                if p_old.exists():
                    p_old.unlink()

            lua_sc_entries.append(
                f"""  {{
    name = "{sname}",
    dist = {dist},
    p1_hp = {p1_hp}, p1_sp = {p1_sp},
    p2_hp = {p2_hp}, p2_sp = {p2_sp},
    obs = {obs},
    p1_delay = {p1_delay},
    trig_dist = {trig_dist_i},
    p1_seq = {_lua_frame_table(p1_seq)},
    p2_seq = {_lua_frame_table(p2_seq)},
    shot_active = "{s_active}",
    shot_mid = "{s_mid}",
    shot_hit = "{s_hit}",
  }}"""
            )
            sc_meta.append({
                "case_id": str(sc.get("case_id") or sc.get("name") or sname),
                "name": sname,
                "p1_input": sc.get("p1_input"),
                "p2_input": sc.get("p2_input"),
                "shot_candidates": [s_active, s_mid, s_hit],
            })

        scenarios_lua = "{\n" + ",\n".join(lua_sc_entries) + "\n}"

        lua_code = f"""-- YYH Character Studio v2.0 Multi-Scenario Headless BizHawk Harness (Snapshot-Isolated + Dual-Mod)
local STATE_PATH = "{stage_state.as_posix()}"
local CLEAN_STATE_PATH = "{clean_state.as_posix()}"
local MOD_PATCH_PATH = "{patch_path_lua}"
local RES_PATH = "{res_json.as_posix()}"
local P1_ROM_IDX = {p1_rom_idx}
local P2_ROM_IDX = {p2_rom_idx}
local SCENARIOS = {scenarios_lua}

local function apply_yyhpatch_in_ram(patch_path)
  if not patch_path or patch_path == "" then return true end
  local f = io.open(patch_path, "rb")
  if not f then return false end
  local data = f:read("*a"); f:close()
  local function u32_le(p)
    local b1, b2, b3, b4 = data:byte(p, p + 3)
    return b1 + b2 * 256 + b3 * 65536 + b4 * 16777216
  end
  local function u32_be(p)
    local b1, b2, b3, b4 = data:byte(p, p + 3)
    return b1 * 16777216 + b2 * 65536 + b3 * 256 + b4
  end
  local n_chunks = u32_le(13)
  memory.usememorydomain("MD CART")
  local pos = 17
  for _ = 1, n_chunks do
    local off = u32_le(pos); local clen = u32_le(pos + 4); pos = pos + 8
    local i = 0
    while i + 4 <= clen do
      memory.write_u32_be(off + i, u32_be(pos + i)); i = i + 4
    end
    while i < clen do
      memory.write_u8(off + i, data:byte(pos + i)); i = i + 1
    end
    pos = pos + clen
  end
  memory.usememorydomain("M68K BUS")
  return true
end

local EMPTY = {{ Up=false, Down=false, Left=false, Right=false, A=false, B=false, C=false, X=false, Y=false, Z=false, Start=false, Mode=false }}
local function pad(tbl)
  local o = {{}}
  for k, v in pairs(EMPTY) do o[k] = v end
  if tbl then for k, v in pairs(tbl) do o[k] = v end end
  return o
end

local function step(p1, p2)
  joypad.set(pad(p1), 1)
  joypad.set(pad(p2), 2)
  emu.frameadvance()
end

-- Boot match cleanly with P1 & P2 in Training Arena
emu.limitframerate(false)
savestate.load(STATE_PATH)
apply_yyhpatch_in_ram(MOD_PATCH_PATH)
memory.usememorydomain("M68K BUS")

local p2_pal = (P2_ROM_IDX == P1_ROM_IDX) and 1 or 0
memory.write_u8(0xFFA100, P1_ROM_IDX); memory.write_u8(0xFFA103, P2_ROM_IDX)
memory.write_u8(0xFFA108, 0);          memory.write_u8(0xFFA10B, p2_pal)
memory.write_u8(0xFFA10C, 1);          memory.write_u8(0xFFA10F, 2)
memory.write_u8(0xFFA110, P1_ROM_IDX); memory.write_u8(0xFFA111, P2_ROM_IDX)
memory.write_u8(0xFFA114, 0);          memory.write_u8(0xFFA115, p2_pal)
memory.write_u8(0xFFA140, P1_ROM_IDX); memory.write_u8(0xFFA141, P2_ROM_IDX)
memory.write_u8(0xFFA160, 0);          memory.write_u8(0xFFA161, p2_pal)
memory.write_u8(0xFFA061, 6)

for _ = 1, 320 do
  step(nil, nil)
  if memory.read_u16_be(0xFF8404) == 0x100 and memory.read_u16_be(0xFF9004) == 0x100 and memory.read_s16_be(0xFF8478) == 223 then
    break
  end
end
for _ = 1, 355 do
  memory.write_u8(0xFF8476, 0); memory.write_u8(0xFF9076, 1)
  step(nil, nil)
end
-- Save pristine battle-ready snapshot right after intro so every scenario starts 100% isolated!
savestate.save(CLEAN_STATE_PATH)

local function read_sub(base)
  local act = memory.read_u16_be(base + 0x04)
  if act ~= 0x100 then return nil end
  local attr = memory.read_u16_be(base + 0x24)
  return {{
    addr = base,
    x = memory.read_u16_be(base + 0x40),
    y = memory.read_u16_be(base + 0x44),
    vx = memory.read_s32_be(base + 0x10),
    vy = memory.read_s32_be(base + 0x14),
    bank = memory.read_u32_be(base + 0x20),
    cram_line = math.floor((attr % 65536) / 8192) % 4,
    anim = memory.read_u8(base + 0x5F),
    team = memory.read_u8(base + 0x6E),
  }}
end

local function sub_list_json(lst)
  if not lst then return "[]" end
  local parts = {{}}
  for _, b in ipairs(lst) do
    parts[#parts + 1] = string.format(
      '{{"addr":"0x%06X","x":%d,"y":%d,"vx":%.3f,"vy":%.3f,"bank":"0x%08X","cram_line":%d,"anim":%d,"team":%d}}',
      b.addr, b.x, b.y, b.vx / 65536.0, b.vy / 65536.0, b.bank, b.cram_line, b.anim, b.team
    )
  end
  return "[" .. table.concat(parts, ",") .. "]"
end

local function int_set_json(arr, as_hex)
  local parts = {{}}
  for _, v in ipairs(arr) do
    if as_hex then parts[#parts + 1] = string.format('"0x%02X"', v)
    else parts[#parts + 1] = tostring(v) end
  end
  return "[" .. table.concat(parts, ",") .. "]"
end

local function push_uniq(arr, seen, val)
  if not seen[val] then seen[val] = true; arr[#arr + 1] = val end
end

local function counts_json(tbl, as_hex)
  local parts = {{}}
  for k, v in pairs(tbl) do
    if as_hex then parts[#parts + 1] = string.format('"0x%02X":%d', k, v)
    else parts[#parts + 1] = string.format('"%d":%d', k, v) end
  end
  return "{{" .. table.concat(parts, ",") .. "}}"
end

local p1_hb_ptr = memory.read_u32_be(0xFF848C)
local sc_jsons = {{}}

for _, sc in ipairs(SCENARIOS) do
  -- Reload pristine battle-ready snapshot before EVERY scenario (0 KO/knockdown/sub-object contamination!)
  savestate.load(CLEAN_STATE_PATH)
  apply_yyhpatch_in_ram(MOD_PATCH_PATH)
  memory.usememorydomain("M68K BUS")
  local x1 = 875
  local x2 = x1 + sc.dist
  memory.write_u16_be(0xFF8440, x1);     memory.write_u16_be(0xFF9040, x2)
  memory.write_u16_be(0xFF849C, 0x140);  memory.write_u16_be(0xFF909C, 0x140)
  memory.write_u16_be(0xFF8444, 0x140);  memory.write_u16_be(0xFF9044, 0x140)
  memory.write_u8(0xFF8461, 0);          memory.write_u8(0xFF9061, 1)
  memory.write_u16_be(0xFF8478, sc.p1_hp); memory.write_u16_be(0xFF847A, sc.p1_hp); memory.write_u16_be(0xFF84B8, sc.p1_sp)
  memory.write_u16_be(0xFF9078, sc.p2_hp); memory.write_u16_be(0xFF907A, sc.p2_hp); memory.write_u16_be(0xFF90B8, sc.p2_sp)
  memory.write_u8(0xFF8476, 0);          memory.write_u8(0xFF9076, 1)
  for _ = 1, 10 do step(nil, nil) end

  -- A7: Capture exact pre-input WRAM conditions so cross-backend comparison is 100% transparent!
  local x1_pre = memory.read_u16_be(0xFF8440)
  local x2_pre = memory.read_u16_be(0xFF9040)
  local y1_pre = memory.read_u16_be(0xFF8444)
  local y2_pre = memory.read_u16_be(0xFF9044)
  local p1_fid_ram = memory.read_u16_be(0xFF8420)
  local p2_fid_ram = memory.read_u16_be(0xFF9020)
  local p1_slot_ram = memory.read_u8(0xFFA100)
  local p2_slot_ram = memory.read_u8(0xFFA103)
  local stage_id_ram = memory.read_u8(0xFFA061)
  local p1_fac_pre = memory.read_u8(0xFF8461)
  local p2_fac_pre = memory.read_u8(0xFF9061)
  local p1_anim_pre = memory.read_u8(0xFF845F)
  local p2_anim_pre = memory.read_u8(0xFF905F)
  local diff_ram = memory.read_u8(0xFFA05B)
  local clk_a010 = memory.read_u16_be(0xFFA010)
  local clk_a012 = memory.read_u16_be(0xFFA012)
  local opt_hex_parts = {{}}
  for o = 0, 19 do opt_hex_parts[#opt_hex_parts + 1] = string.format("%02X", memory.read_u8(0xFFA050 + o)) end
  local opt_hex = table.concat(opt_hex_parts, "")
  local cond_json = string.format(
    '{{"backend":"bizhawk","init_state_source":"build_2p.state","coord_unit":"md_world_px_u16 (0xFF8440 / 0xFF9040)","p1_rom_idx":%d,"p2_rom_idx":%d,"p1_fighter_id_ram":%d,"p2_fighter_id_ram":%d,"p1_slot_ram":%d,"p2_slot_ram":%d,"stage_id":%d,"requested_distance":%d,"x1_written":%d,"x2_written":%d,"x1_pre_input":%d,"x2_pre_input":%d,"dx_pre_input":%d,"y1_pre_input":%d,"y2_pre_input":%d,"p1_facing_pre_input":%d,"p2_facing_pre_input":%d,"p1_anim_pre_input":%d,"p2_anim_pre_input":%d,"p1_hp_start":%d,"p2_hp_start":%d,"difficulty_ram":%d,"options_ram_hex":"%s","settle_frames":10,"wram_clock_a010":%d,"wram_clock_a012":%d,"input_start_frame":%d,"input_len_frames":%d}}',
    P1_ROM_IDX, P2_ROM_IDX, p1_fid_ram, p2_fid_ram, p1_slot_ram, p2_slot_ram, stage_id_ram,
    sc.dist, x1, x2, x1_pre, x2_pre, x2_pre - x1_pre, y1_pre, y2_pre,
    p1_fac_pre, p2_fac_pre, p1_anim_pre, p2_anim_pre, sc.p1_hp, sc.p2_hp, diff_ram, opt_hex,
    clk_a010, clk_a012, sc.p1_delay, #sc.p1_seq
  )

  local states, states_seen, state_counts = {{}}, {{}}, {{}}
  local anims, anims_seen, anim_counts = {{}}, {{}}, {{}}
  local p2_states, p2_states_seen = {{}}, {{}}
  local tags, tags_seen = {{}}, {{}}
  local max_scanline_est = 0
  local p1_hp_min = sc.p1_hp
  local p1_sp_min = sc.p1_sp
  local p1_sp_max = sc.p1_sp
  local p2_hp_min = sc.p2_hp
  local last_p2_hp = sc.p2_hp
  local p2_hit_drops = 0
  local hit_frame_rel = -1
  local hit_frame_abs = -1
  local hit_frame_since_input = -1
  local hit_p1_x = -1
  local hit_p2_x = -1
  local hit_wram_a010 = -1
  local hit_wram_a012 = -1
  local peak_subs = 0
  local peak_snap = nil
  local peak_frame = -1
  local mid_snap = nil
  local z80_frames = 0
  local crashed = false
  local crash_pc = 0
  local reflected = false
  local p2_proj_seen = false
  local p2_proj_was_enemy = {{}}
  local move_started_frame = -1
  local earliest_actionable_frame = -1
  local earliest_guard_frame = -1
  local guard_proof_verified = false
  local p2_attacked = false
  local obs_frames_completed = 0
  local phase2_sub12_active_before = (memory.read_u16_be(0xFF8504) == 0x0100 and memory.read_u32_be(0xFF8500) == 0x00013FC8)
  local phase2_sub12_consumed = false
  local nine_dragons_spawned = 0

  local p1_started = (sc.trig_dist < 0 and sc.p1_delay == 0)
  local p1_idx = 1
  local p2_idx = 1
  local shot_a_done, shot_m_done, shot_h_done = false, false, false
  local active_frame = -1

  local total_frames = math.max(#sc.p1_seq, #sc.p2_seq) + sc.obs
  for f = 1, total_frames do
    obs_frames_completed = f
    -- Check conditional trigger (e.g. Spirit Mirror Reflect when P2 projectile approaches!)
    if not p1_started then
      if sc.trig_dist >= 0 then
        local g_x = memory.read_u16_be(0xFF8440)
        for _, pb in ipairs({{0xFF9100, 0xFF9200, 0xFF9300}}) do
          if memory.read_u16_be(pb + 0x04) == 0x100 and memory.read_s32_be(pb + 0x10) < 0 then
            local dx = memory.read_u16_be(pb + 0x40) - g_x
            if dx <= sc.trig_dist and dx >= 32 then
              p1_started = true
              break
            end
          end
        end
      elseif f > sc.p1_delay then
        p1_started = true
      end
    end

    local in1 = nil
    if p1_started and p1_idx <= #sc.p1_seq then
      in1 = sc.p1_seq[p1_idx]; p1_idx = p1_idx + 1
    end
    local in2 = nil
    if p2_idx <= #sc.p2_seq then
      in2 = sc.p2_seq[p2_idx]; p2_idx = p2_idx + 1
    end

    step(in1, in2)

    -- Check 68000 crash / exception PC
    local pc = emu.getregister("M68K PC")
    if pc >= 0x200 and pc <= 0x220 then
      crashed = true; crash_pc = pc; break
    end

    -- Check Z80 Bank 0x2E00 custom voice playback
    memory.usememorydomain("Z80 RAM")
    if memory.read_u8(0x1F87) ~= 0 and memory.read_u8(0x1F80) == 0x2E and memory.read_u8(0x1F81) == 0x00 then
      z80_frames = z80_frames + 1
    end
    memory.usememorydomain("M68K BUS")

    local st1 = memory.read_u8(0xFF845D)
    local an1 = memory.read_u8(0xFF845F)
    local tg1 = memory.read_u8(0xFF844C)
    local st2 = memory.read_u8(0xFF905D)
    state_counts[st1] = (state_counts[st1] or 0) + 1
    anim_counts[an1] = (anim_counts[an1] or 0) + 1
    if st1 ~= 0 then push_uniq(states, states_seen, st1) end
    if st1 ~= 0 then push_uniq(anims, anims_seen, an1) end
    if st2 ~= 0 then push_uniq(p2_states, p2_states_seen, st2) end
    if tg1 ~= 0 then push_uniq(tags, tags_seen, tg1) end

    if st2 >= 0x03 and st2 ~= 0x04 and st2 ~= 0x05 and st2 ~= 0x06 and st2 ~= 0x07 and st2 ~= 0x08 and st2 ~= 0x09 and st2 ~= 0x0A and st2 ~= 0x0C and st2 ~= 0x0D and st2 ~= 0x0E and st2 ~= 0x10 and st2 ~= 0x11 then
      p2_attacked = true
    end
    if move_started_frame < 0 and st1 >= 0x03 then move_started_frame = f end
    if move_started_frame > 0 and earliest_actionable_frame < 0 and f > move_started_frame + 2 then
      if st1 == 0x00 or st1 == 0x01 or st1 == 0x02 or st1 == 0x04 then
        earliest_actionable_frame = f - move_started_frame
      end
    end
    if move_started_frame > 0 and p2_attacked and (st1 == 0x10 or st1 == 0x11) and earliest_guard_frame < 0 then
      earliest_guard_frame = f - move_started_frame
      guard_proof_verified = true
    end
    if phase2_sub12_active_before and not phase2_sub12_consumed then
      if not (memory.read_u16_be(0xFF8504) == 0x0100 and memory.read_u32_be(0xFF8500) == 0x00013FC8) then
        phase2_sub12_consumed = true
      end
    end
    local pool_cnt = 0
    for pi = 0, 15 do
      local pbase = 0xFF9400 + pi * 0x80
      if memory.read_u16_be(pbase + 0x04) == 0x0100 or memory.read_u32_be(pbase) ~= 0 then
        pool_cnt = pool_cnt + 1
      end
    end
    local ctrl_sp = 0
    if memory.read_u16_be(0xFF8504) == 0x0100 and tg1 == 0x86 then ctrl_sp = memory.read_u8(0xFF854D) end
    if pool_cnt > nine_dragons_spawned then nine_dragons_spawned = pool_cnt end
    if ctrl_sp > nine_dragons_spawned then nine_dragons_spawned = ctrl_sp end

    -- Track P1 sub-objects + live scanline pixel-occupancy estimate (2 fighters ~128px + active sub-objects ~40px each)
    local cur_subs = {{}}
    for _, sb in ipairs({{0xFF8500, 0xFF8600, 0xFF8700}}) do
      local info = read_sub(sb)
      if info then cur_subs[#cur_subs + 1] = info end
    end
    local act_subs_total = #cur_subs
    for _, pb in ipairs({{0xFF9100, 0xFF9200, 0xFF9300}}) do
      if memory.read_u16_be(pb + 0x04) == 0x100 then act_subs_total = act_subs_total + 1 end
    end
    local est_line_px = 144 + act_subs_total * 40
    if est_line_px > max_scanline_est then max_scanline_est = est_line_px end
    if #cur_subs > peak_subs then
      peak_subs = #cur_subs
      peak_snap = cur_subs
      peak_frame = f
      shot_a_done = false
      shot_m_done = false
    elseif #cur_subs == peak_subs and peak_subs > 0 and f == peak_frame + 2 then
      peak_snap = cur_subs
      if not shot_a_done then client.screenshot(sc.shot_active); shot_a_done = true end
    elseif #cur_subs == peak_subs and peak_subs > 0 and f == peak_frame + 8 then
      mid_snap = cur_subs
      if not shot_m_done then client.screenshot(sc.shot_mid); shot_m_done = true end
    end

    -- Fallback active/mid screenshots for melee/utility/reflect moves without P1 sub-objects
    if st1 >= 0x03 and active_frame < 0 then active_frame = f end
    if active_frame > 0 and f == active_frame + 10 and not shot_a_done then
      client.screenshot(sc.shot_active); shot_a_done = true
    end
    if active_frame > 0 and f == active_frame + 18 and not shot_m_done then
      client.screenshot(sc.shot_mid); shot_m_done = true
    end

    -- Track P2 sub-objects for reflection detection (team 2 -> 1 and vx < 0 -> vx > 0)
    for _, pb in ipairs({{0xFF9100, 0xFF9200, 0xFF9300}}) do
      local info = read_sub(pb)
      if info then
        if info.team == 2 and info.vx < 0 then
          p2_proj_was_enemy[pb] = true
          p2_proj_seen = true
        elseif p2_proj_was_enemy[pb] and info.team == 1 and info.vx > 0 then
          reflected = true
          if not shot_m_done then client.screenshot(sc.shot_mid); shot_m_done = true end
        end
      end
    end

    local hp1 = memory.read_s16_be(0xFF8478)
    local sp1 = memory.read_u16_be(0xFF84B8)
    local hp2 = memory.read_s16_be(0xFF9078)
    if hp1 < p1_hp_min then p1_hp_min = hp1 end
    if sp1 < p1_sp_min then p1_sp_min = sp1 end
    if sp1 > p1_sp_max then p1_sp_max = sp1 end
    if hp2 < last_p2_hp then
      p2_hit_drops = p2_hit_drops + 1
      if hit_frame_rel < 0 then
        hit_frame_rel = f
        hit_frame_abs = 10 + f
        hit_frame_since_input = f - sc.p1_delay
        hit_p1_x = memory.read_u16_be(0xFF8440)
        hit_p2_x = memory.read_u16_be(0xFF9040)
        hit_wram_a010 = memory.read_u16_be(0xFFA010)
        hit_wram_a012 = memory.read_u16_be(0xFFA012)
      end
      last_p2_hp = hp2
      if not shot_h_done then client.screenshot(sc.shot_hit); shot_h_done = true end
    end
    if hp2 < p2_hp_min then p2_hp_min = hp2 end
  end

  local p1_hp_end = memory.read_s16_be(0xFF8478)
  local p2_hp_end = memory.read_s16_be(0xFF9078)
  local eaf_str = (earliest_actionable_frame >= 0) and tostring(earliest_actionable_frame) or "null"
  local egf_str = (guard_proof_verified and earliest_guard_frame >= 0) and tostring(earliest_guard_frame) or "null"
  local hfr_str = (hit_frame_rel >= 0) and tostring(hit_frame_rel) or "null"
  local hfa_str = (hit_frame_abs >= 0) and tostring(hit_frame_abs) or "null"
  local hfs_str = (hit_frame_rel >= 0) and tostring(hit_frame_since_input) or "null"
  local h1x_str = (hit_p1_x >= 0) and tostring(hit_p1_x) or "null"
  local h2x_str = (hit_p2_x >= 0) and tostring(hit_p2_x) or "null"
  local hdx_str = (hit_p1_x >= 0 and hit_p2_x >= 0) and tostring(hit_p2_x - hit_p1_x) or "null"
  local ha0_str = (hit_wram_a010 >= 0) and tostring(hit_wram_a010) or "null"
  local ha2_str = (hit_wram_a012 >= 0) and tostring(hit_wram_a012) or "null"
  sc_jsons[#sc_jsons + 1] = string.format(
    '{{"name":"%s","distance":%d,"backend_conditions":%s,"crashed":%s,"crash_pc":"0x%06X","p1_states_seen":%s,"p1_anims_seen":%s,"p1_state_frame_counts":%s,"p1_anim_frame_counts":%s,"p2_states_seen":%s,"p1_custom_tags_seen":%s,"peak_p1_sub_objs":%d,"max_scanline_est_px":%d,"sub_objs_peak_snap":%s,"sub_objs_mid_snap":%s,"p1_hp_start":%d,"p1_hp_min":%d,"p1_hp_end":%d,"p1_sp_start":%d,"p1_sp_min":%d,"p1_sp_max":%d,"p2_hp_start":%d,"p2_hp_min":%d,"p2_hp_end":%d,"p2_damage_dealt":%d,"p2_hit_drops":%d,"hit_frame_rel":%s,"hit_frame_abs":%s,"hit_frame_since_input":%s,"hit_p1_x":%s,"hit_p2_x":%s,"hit_dx":%s,"hit_wram_clock_a010":%s,"hit_wram_clock_a012":%s,"reflected_detected":%s,"p2_projectile_seen":%s,"move_started_frame":%d,"obs_frames_completed":%d,"earliest_actionable_frame":%s,"earliest_guard_frame":%s,"guard_proof_verified":%s,"phase2_sub12_active_before":%s,"phase2_sub12_consumed":%s,"nine_dragons_spawned":%d,"z80_voice_frames":%d}}',
    sc.name, sc.dist, cond_json, tostring(crashed), crash_pc,
    int_set_json(states, true), int_set_json(anims, false),
    counts_json(state_counts, true), counts_json(anim_counts, false),
    int_set_json(p2_states, true), int_set_json(tags, true),
    peak_subs, max_scanline_est, sub_list_json(peak_snap), sub_list_json(mid_snap),
    sc.p1_hp, p1_hp_min, p1_hp_end, sc.p1_sp, p1_sp_min, p1_sp_max,
    sc.p2_hp, p2_hp_min, p2_hp_end, sc.p2_hp - p2_hp_min, p2_hit_drops,
    hfr_str, hfa_str, hfs_str, h1x_str, h2x_str, hdx_str, ha0_str, ha2_str,
    tostring(reflected), tostring(p2_proj_seen), move_started_frame, obs_frames_completed, eaf_str, egf_str, tostring(guard_proof_verified),
    tostring(phase2_sub12_active_before), tostring(phase2_sub12_consumed), nine_dragons_spawned, z80_frames
  )
end

local out = io.open(RES_PATH, "w")
out:write(string.format(
  '{{"ok":true,"p1_rom_idx":%d,"p2_rom_idx":%d,"hitbox_ptr":"0x%08X","scenarios":[%s]}}',
  P1_ROM_IDX, P2_ROM_IDX, p1_hb_ptr, table.concat(sc_jsons, ",")
))
out:close()
client.exit()
"""
        lua_path = stage_dir / "bizhawk_harness.lua"
        lua_path.write_text(lua_code, encoding="utf-8")

        cmd = [
            str(EMU_EXE),
            str(official_ascii_rom),
            f"--config={cfg_path}",
            f"--lua={lua_path}",
            "--chromeless",
        ]
        proc = subprocess.run(cmd, cwd=str(EMU_EXE.parent), capture_output=True, text=True, timeout=timeout_sec)
        if not res_json.exists():
            raise RuntimeError(f"BizHawk 自动化测试未生成结果文件 (rc={proc.returncode}): {proc.stderr[:400]}")

        raw_res = json.loads(res_json.read_text(encoding="utf-8"))

        # Enrich each scenario with pairwise sub-object separation distances + existing screenshot paths
        any_crashed = False
        total_z80 = 0
        for idx, sc_res in enumerate(raw_res.get("scenarios", [])):
            if sc_res.get("crashed"):
                any_crashed = True
            total_z80 += int(sc_res.get("z80_voice_frames", 0))
            for snap_key, out_key in (
                ("sub_objs_peak_snap", "min_pairwise_dist_peak_px"),
                ("sub_objs_mid_snap", "min_pairwise_dist_mid_px"),
            ):
                subs = sc_res.get(snap_key) or []
                if len(subs) >= 2:
                    dists = [
                        math.hypot(subs[i]["x"] - subs[j]["x"], subs[i]["y"] - subs[j]["y"])
                        for i in range(len(subs))
                        for j in range(i + 1, len(subs))
                    ]
                    sc_res[out_key] = round(min(dists), 1)
                else:
                    sc_res[out_key] = None
            sc_res["case_id"] = sc_meta[idx]["case_id"]
            sc_res["screenshots"] = [sp for sp in sc_meta[idx]["shot_candidates"] if Path(sp).exists()]
            sc_res["p1_input"] = sc_meta[idx]["p1_input"]
            sc_res["p2_input"] = sc_meta[idx]["p2_input"]

        return {
            "ok": not any_crashed,
            "project_id": pid,
            "project_kind": proj.get("project_kind", "original"),
            "p1_slot": p1_slot,
            "p1_rom_idx": p1_rom_idx,
            "opponent_slot": opp_slot,
            "opponent_mod_id": opponent_mod_id,
            "p2_rom_idx": p2_rom_idx,
            "hitbox_ptr": raw_res.get("hitbox_ptr"),
            "crashed": any_crashed,
            "total_z80_voice_frames": total_z80,
            "zero_rom_modified_on_disk": bool(patch_rep.get("zero_rom_modified_on_disk", True)),
            "patch_bytes": patch_rep.get("patch_bytes"),
            "engine_bytes": patch_rep.get("engine_bytes"),
            "screenshot_dir": str(shot_root),
            "scenarios": raw_res.get("scenarios", []),
        }


def _build_full_acceptance_scenarios(proj: dict[str, Any]) -> list[dict[str, Any]]:
    """Delegate to the declarative Scenario Planner (no silent truncation!)."""
    from .scenario_engine import plan_verification_scenarios

    return plan_verification_scenarios(proj)


def _render_acceptance_sheet(pid: str, thumbs: list[tuple[str, str, bool]]) -> Path | None:
    if not thumbs:
        return None
    from PIL import Image, ImageDraw, ImageFont

    cjk_font = None
    for fpath in (
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        "/System/Library/Fonts/PingFang.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    ):
        if Path(fpath).exists():
            try:
                cjk_font = ImageFont.truetype(fpath, 13)
                break
            except Exception:
                pass
    cols = min(3, len(thumbs))
    rows = (len(thumbs) + cols - 1) // cols
    cw, ch = 320, 224
    header_h = 26
    sheet = Image.new("RGB", (cols * cw, rows * (ch + header_h)), (14, 18, 28))
    dr = ImageDraw.Draw(sheet)
    for ti, (lbl, sp, ok_flag) in enumerate(thumbs):
        r, c = divmod(ti, cols)
        x0, y0 = c * cw, r * (ch + header_h)
        bar_col = (18, 68, 46) if ok_flag else (95, 38, 30)
        dr.rectangle([x0, y0, x0 + cw - 1, y0 + header_h - 1], fill=bar_col)
        draw_lbl = lbl[:42] if cjk_font is not None else lbl.encode("ascii", "ignore").decode("ascii")[:44]
        dr.text((x0 + 6, y0 + 5), draw_lbl, fill=(242, 246, 255), font=cjk_font)
        try:
            im = Image.open(sp).convert("RGB").resize((cw, ch), Image.NEAREST)
            sheet.paste(im, (x0, y0 + header_h))
        except Exception:
            pass
    sheet_path = (project_dir(pid) / "build" / "auto_acceptance_sheet.png").resolve()
    sheet_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(sheet_path)
    return sheet_path


def run_auto_acceptance(
    pid: str,
    *,
    opponent_slot: int | None = None,
    opponent_mod_id: str | None = None,
    base_rom: str | Path | None = None,
    timeout_sec: int = 160,
    run_emulator: bool = True,
    scope: str | None = None,
    focus_anim_id: int | None = None,
    backend_preference: str = "auto",
    acceptance_intent: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Unified Honest Acceptance Gate (v2.2).

    Separates technical check, content integrity, runtime scenario verification, human review,
    and delivery state so missing backends, placeholder frames, untouched templates, or wrong-move
    hits can NEVER be misreported as passing.
    """
    import os
    from .acceptance_engine import (
        aggregate_acceptance_report,
        audit_content_integrity,
        probe_runtime_backends,
    )
    from .mod_patcher import build_runtime_mod_patch_from_project
    from .project_io import (
        _load_all_project_frames,
        compute_project_diff_summary,
        get_project_quality_audit,
        get_project_review_state,
        get_project_revision,
        validate_project,
    )
    from .scenario_engine import _P2_HIT_REACTION_STATES, evaluate_scenario_trace, plan_verification_scenarios
    from .skill_forge import lint_project_skills
    from .storage_core import save_acceptance_report

    proj = load_project_json(pid)
    rev_info = get_project_revision(pid, proj)
    revision = rev_info["revision"]
    is_vanilla = proj.get("project_kind") == "vanilla_mod" and proj.get("vanilla_slot") is not None
    eff_scope = scope or ("vanilla_skill_mod" if is_vanilla else "original_full")
    if eff_scope == "auto":
        eff_scope = "vanilla_skill_mod" if is_vanilla else "original_full"

    diff_summary = compute_project_diff_summary(pid, proj, base_rom_path=base_rom)
    changed_anims = list(diff_summary.get("all_changed_animations") or [])

    lint_issues = lint_project_skills(proj)
    lint_errors = [i for i in lint_issues if i.get("severity") == "error"]
    qa = get_project_quality_audit(pid)
    val = validate_project(pid)
    patch_ok = False
    patch_rep: dict[str, Any] = {"ok": False, "zero_rom_modified_on_disk": True}
    patch_err = ""
    try:
        _, patch_rep = build_runtime_mod_patch_from_project(pid, out_patch_path=None, base_rom_path=base_rom)
        patch_ok = bool(patch_rep.get("ok"))
    except Exception as exc:
        patch_err = str(exc)

    min_score = 85
    static_ok = (
        len(lint_errors) == 0
        and bool(qa.get("ok"))
        and int(qa.get("score", 0)) >= min_score
        and bool(val.get("ok"))
        and patch_ok
        and bool(patch_rep.get("zero_rom_modified_on_disk", True))
    )
    tech_hard_errors = list(qa.get("hard_errors") or []) + list(val.get("errors") or [])
    if patch_err:
        tech_hard_errors.append(f"运行时内存补丁编译失败: {patch_err}")

    technical_block = {
        "status": "pass" if static_ok else "fail",
        "score": qa.get("score"),
        "grade": qa.get("grade"),
        "score_scope": qa.get("score_scope", "original_technical_diagnostic"),
        "hard_errors": tech_hard_errors,
        "warnings": list(qa.get("advisory_warnings") or []),
        "lint_error_count": len(lint_errors),
        "lint_warning_count": len(lint_issues) - len(lint_errors),
        "validate_errors": val.get("errors") or [],
        "patch_ok": patch_ok,
        "patch_bytes": patch_rep.get("patch_bytes"),
        "engine_bytes": patch_rep.get("engine_bytes"),
        "zero_rom_modified_on_disk": bool(patch_rep.get("zero_rom_modified_on_disk", True)),
    }

    frames_dict = {} if is_vanilla else _load_all_project_frames(pid)
    content_block = audit_content_integrity(
        pid,
        proj,
        frames_dict,
        scope=eff_scope,
        base_rom_path=base_rom,
    )

    # =========================================================================
    # Round 5 (P0): Three-Version Baseline Separation + Dereferenced Field Diff
    #   1. Vanilla ROM (`vanilla_proj`) -> cumulative overview & historical list
    #   2. Frozen Round-Start Snapshot (`round_baseline_proj`) -> current-round target,
    #      protected fields, unauthorized splash, and same-condition runtime compare
    #   3. Candidate (`proj`) -> current saved project being evaluated
    # =========================================================================
    from .project_io import (
        compute_all_dereferenced_diffs,
        compute_anim_frame_data,
        compute_dereferenced_anim_diff,
        evaluate_field_level_violations,
    )
    from .storage_core import load_snapshot_record
    from .task_engine import ASPECT_LABELS, parse_modification_spec

    review_state_pre = get_project_review_state(pid)
    saved_intent = (
        review_state_pre.get("active_intent")
        if isinstance(review_state_pre, dict) and isinstance(review_state_pre.get("active_intent"), dict)
        else None
    )

    baseline_block: dict[str, Any] | None = None
    effective_intent: dict[str, Any] | None = None
    req_intent_raw = dict(acceptance_intent) if isinstance(acceptance_intent, dict) and acceptance_intent else None

    # Check cross-project contamination FIRST (R5-04)
    if req_intent_raw is not None:
        req_ipid = str(req_intent_raw.get("project_id") or "").strip()
        if req_ipid and req_ipid != pid:
            baseline_block = {
                "code": "baseline_project_mismatch",
                "status": "not_run",
                "reason": (
                    f"验收目标归属于工程「{req_ipid}」，与当前待验工程「{pid}」不符，"
                    "已拒绝混用工程或退回原版；当前修改已保留，请先重新确认当前工程的目标与起点。"
                ),
            }

    if baseline_block is None:
        if req_intent_raw is not None:
            effective_intent = dict(req_intent_raw)
            # Inherit server-frozen baseline binding when matching saved active_intent for this project
            if (
                isinstance(saved_intent, dict)
                and saved_intent.get("project_id") == pid
                and saved_intent.get("baseline_snapshot_id")
            ):
                same_id = bool(
                    effective_intent.get("intent_id")
                    and effective_intent.get("intent_id") == saved_intent.get("intent_id")
                )
                same_goal_target = (
                    str(effective_intent.get("goal_text") or "").strip() == str(saved_intent.get("goal_text") or "").strip()
                    and str(effective_intent.get("target_anim_id")) == str(saved_intent.get("target_anim_id"))
                )
                same_snap = bool(
                    effective_intent.get("baseline_snapshot_id")
                    and effective_intent.get("baseline_snapshot_id") == saved_intent.get("baseline_snapshot_id")
                )
                if same_id or same_goal_target or same_snap:
                    # The confirmed round owns the units, including after an app restart.
                    if same_id or same_snap or (same_goal_target and not effective_intent.get("intent_id")):
                        effective_intent["damage_target_mode"] = saved_intent.get("damage_target_mode") or "config_damage"
                    effective_intent.setdefault("intent_id", saved_intent.get("intent_id"))
                    if not effective_intent.get("baseline_snapshot_id"):
                        effective_intent["baseline_snapshot_id"] = saved_intent["baseline_snapshot_id"]
                    if not effective_intent.get("baseline_revision"):
                        effective_intent["baseline_revision"] = saved_intent.get("baseline_revision")
                    if not effective_intent.get("baseline_content_hash"):
                        effective_intent["baseline_content_hash"] = saved_intent.get("baseline_content_hash")
                    if not effective_intent.get("baseline_summary"):
                        effective_intent["baseline_summary"] = saved_intent.get("baseline_summary")
                    if not effective_intent.get("actions") and saved_intent.get("actions"):
                        effective_intent["actions"] = list(saved_intent["actions"])
        elif isinstance(saved_intent, dict) and saved_intent.get("project_id") == pid and saved_intent.get("confirmed_by_player"):
            effective_intent = dict(saved_intent)

        # Server independently re-parses goal_text & preserve_text (NEVER relies on client/model self-report!)
        if isinstance(effective_intent, dict):
            g_txt = str(effective_intent.get("goal_text") or "").strip()
            p_txt = str(effective_intent.get("preserve_text") or "").strip()
            if g_txt or p_txt:
                srv_es = parse_modification_spec(g_txt, p_txt)
                # Preserve any explicit client actions ONLY when server found no actions; if client stripped numeric values, server recovers them!
                if srv_es.get("actions"):
                    effective_intent["actions"] = srv_es["actions"]
                if srv_es.get("target_aspects"):
                    effective_intent["target_aspects"] = srv_es["target_aspects"]
                if srv_es.get("protected_aspects"):
                    merged_pa = list(effective_intent.get("protected_aspects") or [])
                    for a in srv_es["protected_aspects"]:
                        if a not in merged_pa:
                            merged_pa.append(a)
                    # Do NOT keep stale over-expanded "frames" when server says active-only protection!
                    if not srv_es.get("constraints", {}).get("frames_unchanged") and "frames" not in srv_es["protected_aspects"]:
                        merged_pa = list(srv_es["protected_aspects"])
                    effective_intent["protected_aspects"] = merged_pa
                if srv_es.get("protected_fields"):
                    effective_intent["protected_fields"] = list(
                        dict.fromkeys([*(effective_intent.get("protected_fields") or []), *srv_es["protected_fields"]])
                    )
                if srv_es.get("strict_field_whitelist"):
                    effective_intent["strict_field_whitelist"] = True
                if srv_es.get("unverifiable_runtime_notes"):
                    effective_intent["unverifiable_runtime_notes"] = list(
                        dict.fromkeys([*(effective_intent.get("unverifiable_runtime_notes") or []), *srv_es["unverifiable_runtime_notes"]])
                    )
                if srv_es.get("needs_numeric_clarification"):
                    effective_intent["needs_numeric_clarification"] = True
                eff_c = dict(effective_intent.get("constraints") or {})
                eff_c.update(srv_es.get("constraints") or {})
                effective_intent["constraints"] = eff_c
            # Detect caller explicitly flagging lost/unparsed numeric values even without goal_text
            for act_i in (effective_intent.get("actions") or []):
                if isinstance(act_i, dict) and act_i.get("explicit_numeric_intent") and not act_i.get("numeric_parse_ok", True):
                    effective_intent["needs_numeric_clarification"] = True

    vanilla_proj: dict[str, Any] | None = None
    if is_vanilla:
        try:
            from .vanilla_decoder import get_vanilla_fighter_bundle
            vanilla_proj = get_vanilla_fighter_bundle(int(proj["vanilla_slot"]), base_rom_path=str(base_rom) if base_rom else None)
        except Exception:
            vanilla_proj = None

    # Resolve frozen round-start baseline snapshot (NEVER guess from last save or silently fall back to vanilla!)
    round_baseline_proj: dict[str, Any] | None = None
    baseline_source = "vanilla_rom" if is_vanilla else "none"
    baseline_snapshot_id = ""
    baseline_revision = ""
    baseline_label = "原版 ROM" if is_vanilla else "当前基准"
    baseline_equals_vanilla = True

    if baseline_block is None:
        if isinstance(effective_intent, dict) and effective_intent.get("baseline_snapshot_id"):
            baseline_snapshot_id = str(effective_intent["baseline_snapshot_id"]).strip()
            snap_rec, snap_cfg, snap_err = load_snapshot_record(project_dir(pid), baseline_snapshot_id)
            if snap_err is not None or not isinstance(snap_cfg, dict):
                baseline_block = {
                    "code": "baseline_snapshot_missing",
                    "status": "not_run",
                    "reason": (
                        f"本轮冻结基准快照缺失或损坏（{baseline_snapshot_id}：{snap_err}），"
                        "无法可靠确定本轮起点，已拒绝自动退回原版或判绿；当前修改已保留，请先重新确认本轮目标与起点。"
                    ),
                }
            else:
                round_baseline_proj = snap_cfg
                baseline_revision = str(effective_intent.get("baseline_revision") or (snap_rec or {}).get("revision") or "")
                baseline_source = f"round_snapshot:{baseline_snapshot_id}"
                baseline_label = f"本轮起点 ({baseline_revision})" if baseline_revision else f"本轮起点 ({baseline_snapshot_id})"
                if isinstance(vanilla_proj, dict):
                    baseline_equals_vanilla = len(compute_all_dereferenced_diffs(vanilla_proj, round_baseline_proj)) == 0
                else:
                    baseline_equals_vanilla = False
        elif isinstance(effective_intent, dict):
            # Check if intent refers to a follow-up round without any frozen snapshot!
            g_txt_chk = str(effective_intent.get("goal_text") or "")
            mentions_prev = any(k in g_txt_chk for k in ("上一版", "上版", "基础上", "继续", "再加", "再减"))
            has_vanilla_edits = bool(isinstance(vanilla_proj, dict) and compute_all_dereferenced_diffs(vanilla_proj, proj))
            explicit_non_van_rev = bool(effective_intent.get("baseline_revision") and effective_intent.get("require_frozen_baseline"))
            if explicit_non_van_rev or (mentions_prev and has_vanilla_edits):
                baseline_block = {
                    "code": "baseline_missing",
                    "status": "not_run",
                    "reason": (
                        "本轮任务基于上一版继续修改，但缺少服务端冻结的本轮基准快照（禁止从最后保存猜测或退回原版）；"
                        "当前修改已保留，请先在首页重新确认本轮目标以冻结起点后再验收。"
                    ),
                }
            elif isinstance(vanilla_proj, dict):
                round_baseline_proj = vanilla_proj
                baseline_source = "vanilla_rom"
                baseline_label = "原版 ROM"
                baseline_equals_vanilla = True
        elif isinstance(vanilla_proj, dict):
            round_baseline_proj = vanilla_proj
            baseline_source = "vanilla_rom"
            baseline_label = "原版 ROM"
            baseline_equals_vanilla = True

    # R5-06: Check unparsed explicit numeric target & start-value mismatch against frozen round baseline!
    if baseline_block is None and isinstance(effective_intent, dict):
        if effective_intent.get("needs_numeric_clarification"):
            baseline_block = {
                "code": "numeric_clarification_required",
                "status": "inconclusive",
                "reason": (
                    f"本轮目标包含明确数值要求（「{effective_intent.get('goal_text') or ''}」），"
                    "但结构化目标值缺失或未能解析，禁止按任意改动放行；请澄清确切目标值后再验收。"
                ),
            }
        elif round_baseline_proj is not None and not effective_intent.get("start_value_mismatch_confirmed"):
            t_aid_mm = effective_intent.get("target_anim_id")
            if t_aid_mm is not None and str(t_aid_mm).lstrip("-").isdigit():
                aid_mm = int(t_aid_mm)
                b_kfs_mm = (round_baseline_proj.get("animations") or {}).get(str(aid_mm)) or []
                b_hbs_mm = round_baseline_proj.get("hitboxes") or []
                b_fd_mm = compute_anim_frame_data(b_kfs_mm, b_hbs_mm) if b_kfs_mm else {}
                v_fd_mm = (
                    compute_anim_frame_data((vanilla_proj.get("animations") or {}).get(str(aid_mm)) or [], vanilla_proj.get("hitboxes") or [])
                    if isinstance(vanilla_proj, dict)
                    else {}
                )
                aspect_val_map = {
                    "damage": (b_fd_mm.get("max_damage"), v_fd_mm.get("max_damage")),
                    "startup": (b_fd_mm.get("startup"), v_fd_mm.get("startup")),
                    "active": (b_fd_mm.get("active"), v_fd_mm.get("active")),
                    "recovery": (b_fd_mm.get("recovery"), v_fd_mm.get("recovery")),
                }
                for act_mm in (effective_intent.get("actions") or []):
                    if not isinstance(act_mm, dict):
                        continue
                    v_exp_st = act_mm.get("expected_start_value")
                    asp_mm = str(act_mm.get("aspect") or "")
                    if asp_mm == "damage" and effective_intent.get("damage_target_mode") == "runtime_hp_drop":
                        continue  # compare measured HP after the aligned baseline hit
                    if v_exp_st is not None and asp_mm in aspect_val_map:
                        actual_st, van_st = aspect_val_map[asp_mm]
                        if actual_st is not None and int(actual_st) != int(v_exp_st):
                            asp_lbl_zh = (ASPECT_LABELS.get(asp_mm) or {}).get("zh", asp_mm)
                            van_txt = f"（原版 {van_st}）" if van_st is not None else ""
                            baseline_block = {
                                "code": "start_value_mismatch",
                                "status": "not_run",
                                "reason": (
                                    f"起点数值不符：本轮目标写了「从 {v_exp_st} 改成 {act_mm.get('target_value')}」，"
                                    f"但{baseline_label}中动作 #{aid_mm} 的{asp_lbl_zh}实际为 {actual_st}{van_txt}；"
                                    "请先确认实际起点后再执行验收。"
                                ),
                            }
                            break

    # Compute dereferenced diffs: (a) candidate vs round_start, (b) candidate vs vanilla!
    round_diffs: dict[int, dict[str, Any]] = (
        compute_all_dereferenced_diffs(round_baseline_proj, proj)
        if isinstance(round_baseline_proj, dict)
        else {}
    )
    vanilla_diffs: dict[int, dict[str, Any]] = (
        compute_all_dereferenced_diffs(vanilla_proj, proj)
        if isinstance(vanilla_proj, dict)
        else {}
    )
    round_changed_anims = sorted(round_diffs.keys())
    vanilla_changed_anims = sorted(vanilla_diffs.keys()) if isinstance(vanilla_proj, dict) else list(changed_anims)

    # P0-2 / P0-3 (R6-06..R6-10): Active confirmed round target(s) ALWAYS take precedence over historical preservation!
    intent_target_aids: set[int] = set()
    if isinstance(effective_intent, dict) and effective_intent.get("confirmed_by_player", True):
        t_raw_i = effective_intent.get("target_anim_id")
        if t_raw_i is not None and str(t_raw_i).lstrip("-").isdigit():
            intent_target_aids.add(int(t_raw_i))
        auth_raw_i = effective_intent.get("authorized_anim_ids")
        if isinstance(auth_raw_i, list):
            for x in auth_raw_i:
                if x is not None and str(x).lstrip("-").isdigit():
                    intent_target_aids.add(int(x))

    historical_changed_anims = sorted(
        a for a in vanilla_changed_anims
        if a not in round_diffs and a not in intent_target_aids
    )

    # Effective changed_anims for current round vs historical regression
    effective_changed_anims = round_changed_anims if isinstance(round_baseline_proj, dict) else list(changed_anims)

    # Field-level whitelist & named protected field check on target/authorized anims (R5-07, R5-08)
    field_violations: list[dict[str, Any]] = []
    if baseline_block is None and isinstance(effective_intent, dict):
        t_aid_fv = effective_intent.get("target_anim_id")
        auth_fv_raw = effective_intent.get("authorized_anim_ids")
        auth_fv_ids = (
            {int(x) for x in auth_fv_raw if x is not None and str(x).lstrip("-").isdigit()}
            if isinstance(auth_fv_raw, list) and auth_fv_raw
            else ({int(t_aid_fv)} if (t_aid_fv is not None and str(t_aid_fv).lstrip("-").isdigit()) else set())
        )
        for aid_fv in sorted(auth_fv_ids):
            if aid_fv in round_diffs:
                viols = evaluate_field_level_violations(round_diffs[aid_fv], effective_intent, anim_id=aid_fv)
                field_violations.extend(viols)

    # Build per-move config diffs relative to round_start (with separate vanilla cumulative reference!)
    move_config_diffs: dict[int, dict[str, Any]] = {}
    if isinstance(round_baseline_proj, dict):
        inspect_aids = set(effective_changed_anims) | set(historical_changed_anims) | set(intent_target_aids)
        if focus_anim_id is not None:
            inspect_aids.add(int(focus_anim_id))
        for aid_i in sorted(inspect_aids):
            rd = round_diffs.get(aid_i) or compute_dereferenced_anim_diff(round_baseline_proj, proj, aid_i)
            vd = vanilla_diffs.get(aid_i) or (
                compute_dereferenced_anim_diff(vanilla_proj, proj, aid_i) if isinstance(vanilla_proj, dict) else None
            )
            aid_viols = [v for v in field_violations if int(v.get("anim_id", -1)) == aid_i]
            move_config_diffs[aid_i] = {
                "baseline_source": baseline_source,
                "baseline_label": baseline_label,
                "baseline_damage": rd.get("baseline_damage"),
                "current_damage": rd.get("current_damage"),
                "damage_delta": rd.get("damage_delta"),
                "frame_deltas": rd.get("frame_deltas") or {},
                "baseline_frame_data": rd.get("baseline_frame_data") or {},
                "current_frame_data": rd.get("current_frame_data") or {},
                "field_diffs": rd.get("field_diffs") or [],
                "slot_remaps": rd.get("slot_remaps") or [],
                "field_violations": aid_viols,
                "vanilla_damage": vd.get("baseline_damage") if isinstance(vd, dict) else None,
                "vanilla_damage_delta": vd.get("damage_delta") if isinstance(vd, dict) else None,
                "vanilla_frame_deltas": (vd.get("frame_deltas") or {}) if isinstance(vd, dict) else {},
            }

    planned_cases = plan_verification_scenarios(
        proj,
        scope=eff_scope,
        focus_anim_id=focus_anim_id,
        changed_anims=effective_changed_anims,
        historical_changed_anims=historical_changed_anims,
        required_target_anims=sorted(intent_target_aids),
        acceptance_intent=effective_intent,
        move_config_diffs=move_config_diffs,
    )

    # B01 + B02 + R5-10/11: Check unauthorized edits STRICTLY against current round (`round_changed_anims`),
    # NEVER misclassifying untouched historical edits (`historical_changed_anims`) as current-round splash,
    # YET ALWAYS catching secret reversions back to vanilla (because `round_diffs` catches `14 -> 16`)!
    unauthorized_changed_anims: list[dict[str, Any]] = []
    if baseline_block is None and isinstance(effective_intent, dict) and effective_intent.get("target_anim_id") is not None:
        allow_linked = bool(
            effective_intent.get("allow_linked_anims")
            or (effective_intent.get("constraints") or {}).get("allow_linked_anims")
        )
        if not allow_linked:
            auth_raw = effective_intent.get("authorized_anim_ids")
            if isinstance(auth_raw, list) and auth_raw:
                auth_ids = {int(x) for x in auth_raw if x is not None and str(x).lstrip("-").isdigit()}
            else:
                auth_ids = {int(effective_intent["target_anim_id"])}
            from .treasure_tables import ANIM_META_BY_ID
            for ai in effective_changed_anims:
                if ai not in auth_ids:
                    meta_a = ANIM_META_BY_ID.get(ai) or {}
                    rd_u = round_diffs.get(ai) or {}
                    fdiffs_u = rd_u.get("field_diffs") or []
                    diff_parts = [f"{fd['label']} {fd['before']}→{fd['after']}" for fd in fdiffs_u[:4]]
                    diff_desc = "、".join(diff_parts) if diff_parts else "动作内容变动"
                    van_match_note = "（虽与原版相同，但相对本轮起点已被改动）" if (ai not in vanilla_diffs and isinstance(vanilla_proj, dict)) else ""
                    unauthorized_changed_anims.append({
                        "anim_id": ai,
                        "name": str(meta_a.get("name") or f"动作 #{ai}"),
                        "field_diffs": fdiffs_u,
                        "reason": f"本轮未授权改动（相对{baseline_label}：{diff_desc}）{van_match_note}",
                    })

    covered_anims = {
        int(pc["expected_anim"])
        for pc in planned_cases
        if pc.get("expected_anim") is not None and pc.get("kind") != "unmapped_manual_required"
    }
    all_tracked_anims = sorted(set(effective_changed_anims) | set(historical_changed_anims) | set(intent_target_aids))
    uncovered_changed_anims = [a for a in all_tracked_anims if a not in covered_anims]
    coverage_info = {
        "report_scope": eff_scope,
        "baseline_source": baseline_source,
        "baseline_snapshot_id": baseline_snapshot_id or None,
        "baseline_revision": baseline_revision or None,
        "required_target_anims": sorted(intent_target_aids),
        "changed_animations_vs_vanilla": vanilla_changed_anims,
        "changed_animations_vs_round_start": effective_changed_anims,
        "changed_animations_vs_prev_snapshot": diff_summary.get("changed_animations_vs_prev_snapshot") or [],
        "historical_changed_animations": historical_changed_anims,
        "all_changed_animations": all_tracked_anims,
        "covered_animations": sorted(covered_anims),
        "uncovered_changed_anims": uncovered_changed_anims,
        "unauthorized_changed_anims": unauthorized_changed_anims,
        "field_violations": field_violations,
        "covers_all_changes": len(uncovered_changed_anims) == 0,
        "round_target_covered": all(a in covered_anims for a in intent_target_aids),
    }

    probe = probe_runtime_backends(base_rom=base_rom)
    # BizHawk is permanently retired — NEVER launch EmuHawk.exe even if an old binary sits on disk.
    bizhawk_ready = False
    disable_native = os.environ.get("YYH_DISABLE_NATIVE_SCENARIO_RUNNER", "").strip() in ("1", "true", "yes")
    native_ready = (not disable_native) and bool(probe.get("native_libretro_ok")) and probe["rom_ok"]

    backend_used = "none"
    engine_completed = False
    runtime_reason = ""
    smoke_only = False
    case_results: list[dict[str, Any]] = []
    sheet_path: Path | None = None
    total_z80 = 0
    calibration_summary: dict[str, Any] = {}

    def _is_confirmed_hit(trace: dict[str, Any], exp_anim: int) -> bool:
        anims = {int(x) for x in (trace.get("p1_anims_seen") or [])}
        p2_st = {str(x) for x in (trace.get("p2_states_seen") or [])}
        dmg = int(trace.get("p2_damage_dealt", 0))
        drops = int(trace.get("p2_hit_drops", 0))
        anim_ok = (exp_anim in anims) if exp_anim else bool(anims)
        return bool(anim_ok and drops > 0 and dmg > 0 and bool(p2_st & _P2_HIT_REACTION_STATES))

    def _run_with_baseline_calibration(
        runner_fn: Any,
        exec_cases: list[dict[str, Any]],
        shot_dir: Path,
    ) -> tuple[dict[str, Any], dict[str, dict[str, Any]], dict[str, list[dict[str, Any]]]]:
        """Calibrate hit distances on unmodified vanilla baseline FIRST, then run candidate at exact same gaps."""
        baseline_by_id: dict[str, dict[str, Any]] = {}
        probes_by_id: dict[str, list[dict[str, Any]]] = {}

        hit_cases = [c for c in exec_cases if c.get("kind") == "move_hit_damage" and c.get("calibrate_hit_distance")]
        whiff_cases = [c for c in exec_cases if c.get("kind") == "move_whiff_timing"]

        if is_vanilla and (hit_cases or whiff_cases):
            # Batch 1: primary baseline probes (first 5 gaps per hit move + whiff moves) in ONE emulator boot
            base_batch: list[dict[str, Any]] = []
            for hc in hit_cases:
                cid = str(hc["case_id"])
                dists = list(hc.get("probe_distances") or [60, 56, 52, 48, 44])[:5]
                for d in dists:
                    base_batch.append({
                        **hc,
                        "case_id": f"__base_probe__{cid}__d{d}",
                        "name": f"base_{cid}_d{d}",
                        "distance": int(d),
                        "observe_frames": min(55, int(hc.get("observe_frames", 75))),
                    })
            for wc in whiff_cases:
                cid = str(wc["case_id"])
                base_batch.append({
                    **wc,
                    "case_id": f"__base_whiff__{cid}",
                    "name": f"base_{cid}",
                })
            if base_batch:
                base_shot_dir = shot_dir / "baseline"
                rt_base_data = None if baseline_equals_vanilla else round_baseline_proj
                base_res = runner_fn(
                    pid,
                    scenarios=base_batch,
                    opponent_slot=opponent_slot,
                    opponent_mod_id=None,
                    screenshot_dir=base_shot_dir,
                    base_rom=base_rom,
                    timeout_sec=timeout_sec,
                    vanilla_baseline=(rt_base_data is None),
                    baseline_project_data=rt_base_data,
                )
                base_traces = {
                    str(s.get("case_id") or s.get("name")): s for s in (base_res.get("scenarios") or [])
                }

                # Collect fallback probes if any hit move missed all primary distances
                fallback_batch: list[dict[str, Any]] = []
                for hc in hit_cases:
                    cid = str(hc["case_id"])
                    exp_a = int(hc.get("expected_anim") or 0)
                    dists = list(hc.get("probe_distances") or [60, 56, 52, 48, 44, 68, 40, 36])
                    hist: list[dict[str, Any]] = []
                    matched_d = None
                    matched_tr = None
                    for d in dists[:5]:
                        tr = base_traces.get(f"__base_probe__{cid}__d{d}")
                        if tr is None:
                            continue
                        ok_h = _is_confirmed_hit(tr, exp_a)
                        hist.append({
                            "distance": int(d),
                            "hit": ok_h,
                            "p2_damage_dealt": int(tr.get("p2_damage_dealt", 0)),
                            "p2_hit_drops": int(tr.get("p2_hit_drops", 0)),
                            "p2_states_seen": list(tr.get("p2_states_seen") or []),
                        })
                        if ok_h and matched_d is None:
                            matched_d = int(d)
                            matched_tr = tr
                    if matched_d is None and len(dists) > 5:
                        for d in dists[5:]:
                            fallback_batch.append({
                                **hc,
                                "case_id": f"__base_probe__{cid}__d{d}",
                                "name": f"base_{cid}_d{d}",
                                "distance": int(d),
                                "observe_frames": min(55, int(hc.get("observe_frames", 75))),
                            })
                    probes_by_id[cid] = hist
                    if matched_d is not None and matched_tr is not None:
                        hc["distance"] = matched_d
                        hc["calibrated_distance"] = matched_d
                        baseline_by_id[cid] = matched_tr
                        calibration_summary[cid] = {
                            "expected_anim": exp_a,
                            "calibrated_distance": matched_d,
                            "baseline_damage": int(matched_tr.get("p2_damage_dealt", 0)),
                            "probe_history": hist,
                        }
                    else:
                        # Fallback: keep first probe trace so evaluator marks inconclusive cleanly
                        first_tr = base_traces.get(f"__base_probe__{cid}__d{dists[0]}")
                        if first_tr is not None:
                            baseline_by_id[cid] = first_tr
                        calibration_summary[cid] = {
                            "expected_anim": exp_a,
                            "calibrated_distance": None,
                            "baseline_damage": 0,
                            "probe_history": hist,
                        }

                if fallback_batch:
                    rt_base_data_fb = None if baseline_equals_vanilla else round_baseline_proj
                    fb_res = runner_fn(
                        pid,
                        scenarios=fallback_batch,
                        opponent_slot=opponent_slot,
                        opponent_mod_id=None,
                        screenshot_dir=base_shot_dir / "fallback",
                        base_rom=base_rom,
                        timeout_sec=timeout_sec,
                        vanilla_baseline=(rt_base_data_fb is None),
                        baseline_project_data=rt_base_data_fb,
                    )
                    fb_traces = {
                        str(s.get("case_id") or s.get("name")): s for s in (fb_res.get("scenarios") or [])
                    }
                    for hc in hit_cases:
                        cid = str(hc["case_id"])
                        if hc.get("calibrated_distance") is not None:
                            continue
                        exp_a = int(hc.get("expected_anim") or 0)
                        dists = list(hc.get("probe_distances") or [60, 56, 52, 48, 44, 68, 40, 36])
                        hist = probes_by_id.setdefault(cid, [])
                        for d in dists[5:]:
                            tr = fb_traces.get(f"__base_probe__{cid}__d{d}")
                            if tr is None:
                                continue
                            ok_h = _is_confirmed_hit(tr, exp_a)
                            hist.append({
                                "distance": int(d),
                                "hit": ok_h,
                                "p2_damage_dealt": int(tr.get("p2_damage_dealt", 0)),
                                "p2_hit_drops": int(tr.get("p2_hit_drops", 0)),
                                "p2_states_seen": list(tr.get("p2_states_seen") or []),
                            })
                            if ok_h and hc.get("calibrated_distance") is None:
                                hc["distance"] = int(d)
                                hc["calibrated_distance"] = int(d)
                                baseline_by_id[cid] = tr
                                calibration_summary[cid] = {
                                    "expected_anim": exp_a,
                                    "calibrated_distance": int(d),
                                    "baseline_damage": int(tr.get("p2_damage_dealt", 0)),
                                    "probe_history": hist,
                                }

                for wc in whiff_cases:
                    cid = str(wc["case_id"])
                    tr_w = base_traces.get(f"__base_whiff__{cid}")
                    if tr_w is not None:
                        baseline_by_id[cid] = tr_w

        cand_res = runner_fn(
            pid,
            scenarios=exec_cases,
            opponent_slot=opponent_slot,
            opponent_mod_id=opponent_mod_id,
            screenshot_dir=shot_dir,
            base_rom=base_rom,
            timeout_sec=timeout_sec,
        )

        # B06: When startup changed so hit_frame_abs shifted AND raw HP drop differed, run ONE
        # hit-timing-aligned control probe (shifting input delay to match baseline's exact abs_hit_frame!)
        # so we get deterministic apples-to-apples damage evidence instead of a frame-clock confound!
        cand_by_id = {str(s.get("case_id") or s.get("name")): s for s in (cand_res.get("scenarios") or [])}
        align_cand_batch: list[dict[str, Any]] = []
        align_base_batch: list[dict[str, Any]] = []
        align_meta: dict[str, dict[str, Any]] = {}
        for hc in hit_cases:
            cid = str(hc["case_id"])
            exp_a = int(hc.get("expected_anim") or 0)
            b_tr = baseline_by_id.get(cid)
            c_tr = cand_by_id.get(cid)
            if not b_tr or not c_tr:
                continue
            if not (_is_confirmed_hit(b_tr, exp_a) and _is_confirmed_hit(c_tr, exp_a)):
                continue
            b_abs = b_tr.get("hit_frame_abs")
            c_abs = c_tr.get("hit_frame_abs")
            if b_abs is None or c_abs is None or int(b_abs) == int(c_abs):
                continue
            shift = int(c_abs) - int(b_abs)  # negative if candidate hit earlier (e.g. startup -1 -> shift=-1)
            if abs(shift) > 16:
                continue
            b_dmg_raw = int(b_tr.get("p2_damage_dealt", 0))
            c_dmg_raw = int(c_tr.get("p2_damage_dealt", 0))
            if shift < 0:
                delay_c = -shift
                align_cand_batch.append({
                    **hc,
                    "case_id": f"__align_cand__{cid}",
                    "name": f"align_cand_{cid}",
                    "p1_delay": int(hc.get("p1_delay", 0)) + delay_c,
                    "observe_frames": int(hc.get("observe_frames", 75)) + delay_c,
                })
                align_meta[cid] = {
                    "side": "candidate",
                    "delay_applied": delay_c,
                    "raw_hit_frame_shift": shift,
                    "raw_baseline_damage": b_dmg_raw,
                    "raw_candidate_damage": c_dmg_raw,
                    "target_hit_frame_abs": int(b_abs),
                }
            else:
                delay_b = shift
                align_base_batch.append({
                    **hc,
                    "case_id": f"__align_base__{cid}",
                    "name": f"align_base_{cid}",
                    "p1_delay": int(hc.get("p1_delay", 0)) + delay_b,
                    "observe_frames": int(hc.get("observe_frames", 75)) + delay_b,
                })
                align_meta[cid] = {
                    "side": "baseline",
                    "delay_applied": delay_b,
                    "raw_hit_frame_shift": shift,
                    "raw_baseline_damage": b_dmg_raw,
                    "raw_candidate_damage": c_dmg_raw,
                    "target_hit_frame_abs": int(c_abs),
                }

        if align_cand_batch:
            ac_res = runner_fn(
                pid,
                scenarios=align_cand_batch,
                opponent_slot=opponent_slot,
                opponent_mod_id=opponent_mod_id,
                screenshot_dir=shot_dir / "aligned_ctrl",
                base_rom=base_rom,
                timeout_sec=timeout_sec,
            )
            ac_map = {str(s.get("case_id") or s.get("name")): s for s in (ac_res.get("scenarios") or [])}
            for cid, meta_a in align_meta.items():
                if meta_a["side"] != "candidate":
                    continue
                at = ac_map.get(f"__align_cand__{cid}")
                c_tr = cand_by_id.get(cid)
                b_tr = baseline_by_id.get(cid)
                if at and c_tr and b_tr:
                    a_abs = at.get("hit_frame_abs")
                    a_dmg = int(at.get("p2_damage_dealt", 0))
                    b_dmg = int(b_tr.get("p2_damage_dealt", 0))
                    c_tr["timing_aligned_control"] = {
                        **meta_a,
                        "aligned_candidate_damage": a_dmg,
                        "aligned_baseline_damage": b_dmg,
                        "aligned_damage_delta": a_dmg - b_dmg,
                        "aligned_hit_frame_abs": a_abs,
                        "hit_timing_aligned": (a_abs is not None and int(a_abs) == int(meta_a["target_hit_frame_abs"])),
                    }
        if align_base_batch:
            rt_base_data_ab = None if baseline_equals_vanilla else round_baseline_proj
            ab_res = runner_fn(
                pid,
                scenarios=align_base_batch,
                opponent_slot=opponent_slot,
                opponent_mod_id=None,
                screenshot_dir=shot_dir / "aligned_ctrl_base",
                base_rom=base_rom,
                timeout_sec=timeout_sec,
                vanilla_baseline=(rt_base_data_ab is None),
                baseline_project_data=rt_base_data_ab,
            )
            ab_map = {str(s.get("case_id") or s.get("name")): s for s in (ab_res.get("scenarios") or [])}
            for cid, meta_a in align_meta.items():
                if meta_a["side"] != "baseline":
                    continue
                at = ab_map.get(f"__align_base__{cid}")
                c_tr = cand_by_id.get(cid)
                if at and c_tr:
                    a_abs = at.get("hit_frame_abs")
                    b_dmg = int(at.get("p2_damage_dealt", 0))
                    c_dmg = int(c_tr.get("p2_damage_dealt", 0))
                    c_tr["timing_aligned_control"] = {
                        **meta_a,
                        "aligned_candidate_damage": c_dmg,
                        "aligned_baseline_damage": b_dmg,
                        "aligned_damage_delta": c_dmg - b_dmg,
                        "aligned_hit_frame_abs": a_abs,
                        "hit_timing_aligned": (a_abs is not None and int(a_abs) == int(meta_a["target_hit_frame_abs"])),
                    }

        return cand_res, baseline_by_id, probes_by_id

    if baseline_block is not None:
        backend_used = "none"
        engine_completed = False
        runtime_reason = str(baseline_block["reason"])
    elif not run_emulator:
        backend_used = "skipped_by_user"
        runtime_reason = "skipped_by_user: 用户选择仅运行静态技术检查 (run_emulator=false)，未执行实机招式验证"
    elif not patch_ok:
        backend_used = "none"
        runtime_reason = f"内存补丁编译未通过，跳过实机执行: {patch_err or 'patch_failed'}"
    elif backend_preference == "bizhawk":
        backend_used = "none"
        engine_completed = False
        runtime_reason = "bizhawk_retired: BizHawk 后端已彻底停用，请改用原生纯内存无窗口后端 native_libretro"
    else:
        choose_native = (backend_preference in ("auto", "native_libretro")) and native_ready
        choose_bizhawk = False

        exec_cases = [pc for pc in planned_cases if pc.get("kind") != "unmapped_manual_required"]
        unmapped_cases = [pc for pc in planned_cases if pc.get("kind") == "unmapped_manual_required"]

        if choose_bizhawk or choose_native:
            runner_fn = None
            if choose_bizhawk:
                backend_used = "bizhawk"
                runner_fn = run_bizhawk_scenarios
            else:
                try:
                    from .native_runner import run_native_scenarios

                    backend_used = "native_libretro"
                    runner_fn = run_native_scenarios
                except ImportError:
                    backend_used = "none"
                    engine_completed = False
                    runtime_reason = "no_scenario_runner: 本机未安装可用的逐招实机运行后端"

            if runner_fn is not None:
                shot_dir = (project_dir(pid) / "build" / "auto_acceptance_shots").resolve()
                sc_by_id: dict[str, dict[str, Any]] = {}
                baseline_by_id: dict[str, dict[str, Any]] = {}
                probes_by_id: dict[str, list[dict[str, Any]]] = {}
                if exec_cases:
                    cand_res, baseline_by_id, probes_by_id = _run_with_baseline_calibration(
                        runner_fn, exec_cases, shot_dir
                    )
                    engine_completed = bool(cand_res.get("engine_completed", True))
                    total_z80 = int(cand_res.get("total_z80_voice_frames", 0))
                    sc_by_id = {
                        str(s.get("case_id") or s.get("name")): s for s in (cand_res.get("scenarios") or [])
                    }
                else:
                    engine_completed = True

                thumbs: list[tuple[str, str, bool]] = []
                for pc in planned_cases:
                    cid = str(pc.get("case_id") or pc.get("name"))
                    if pc.get("kind") == "unmapped_manual_required":
                        ev = evaluate_scenario_trace(pc, {})
                        ev["revision"] = revision
                        case_results.append(ev)
                        continue
                    trace = sc_by_id.get(cid)
                    if trace is None:
                        continue
                    if cid in probes_by_id:
                        trace["probe_history"] = probes_by_id[cid]
                    if pc.get("calibrated_distance") is not None:
                        trace["calibrated_distance"] = pc["calibrated_distance"]
                    ev = evaluate_scenario_trace(pc, trace, baseline_trace=baseline_by_id.get(cid))
                    ev["revision"] = revision
                    case_results.append(ev)
                    shots = ev.get("screenshots") or []
                    pick_shot = shots[len(shots) // 2] if shots else ""
                    if pick_shot:
                        lbl = f"{ev['skill_name']} | dmg={ev['p2_damage']} {'PASS' if ev['passed'] else ev['status'].upper()}"
                        thumbs.append((lbl, pick_shot, bool(ev["passed"])))
                sheet_path = _render_acceptance_sheet(pid, thumbs)
        else:
            backend_used = "none"
            engine_completed = False
            missing_list = list(probe.get("missing_dependencies") or [])
            if not EMU_EXE.is_file() and "bizhawk_exe" not in missing_list:
                missing_list.append("bizhawk_exe")
            if not BUILD_STATE.is_file() and "bizhawk_training_state" not in missing_list:
                missing_list.append("bizhawk_training_state")
            runtime_reason = f"no_scenario_runner: 缺少逐招运行后端 ({', '.join(missing_list) or 'none'})"

    review_state = get_project_review_state(pid)
    delivery_state = dict(review_state.get("delivery") or {})
    delivery_state.setdefault("exported", False)
    delivery_state.setdefault("installed", False)
    delivery_state.setdefault("activated", False)

    report = aggregate_acceptance_report(
        project_id=pid,
        revision=revision,
        scope=eff_scope,
        technical=technical_block,
        content=content_block,
        planned_cases=planned_cases,
        case_results=case_results if engine_completed else [],
        backend=backend_used,
        engine_completed=engine_completed,
        runtime_reason=runtime_reason,
        missing_dependencies=probe.get("missing_dependencies") or [],
        review={"status": review_state.get("status", "pending"), "updated_at": review_state.get("updated_at")},
        delivery=delivery_state,
        smoke_only=smoke_only,
        coverage=coverage_info,
        extra={
            "zero_rom_modified_on_disk": bool(patch_rep.get("zero_rom_modified_on_disk", True)),
            "quality_score": qa.get("score"),
            "quality_grade": qa.get("grade"),
            "hard_errors": tech_hard_errors,
            "honest_craft_hints": qa.get("honest_craft_hints") or [],
            "lint_error_count": len(lint_errors),
            "lint_warning_count": len(lint_issues) - len(lint_errors),
            "validate_errors": val.get("errors") or [],
            "patch_bytes": patch_rep.get("patch_bytes"),
            "engine_bytes": patch_rep.get("engine_bytes"),
            "total_z80_voice_frames": total_z80,
            "calibration_summary": calibration_summary,
            "diff_summary": diff_summary,
            "acceptance_intent": effective_intent if isinstance(effective_intent, dict) else None,
            "intent_id": (effective_intent.get("intent_id") if isinstance(effective_intent, dict) else None),
            "check_mode": (
                "round_intent_verification"
                if (isinstance(effective_intent, dict) and effective_intent.get("target_anim_id") is not None)
                else (
                    "manual_unbound_general_check"
                    if (isinstance(saved_intent, dict) and saved_intent.get("unbound_manual_prompt"))
                    else "general_health_check"
                )
            ),
            "already_satisfied_at_baseline": any(bool(c.get("already_satisfied_at_baseline")) for c in case_results),
            "baseline_info": {
                "source": baseline_source,
                "label": baseline_label,
                "snapshot_id": baseline_snapshot_id or None,
                "revision": baseline_revision or None,
                "equals_vanilla": baseline_equals_vanilla,
                "blocked": baseline_block,
            },
            "code": baseline_block["code"] if baseline_block else None,
            "move_config_diffs": move_config_diffs,
            "historical_changed_anims": historical_changed_anims,
            "unauthorized_changed_anims": unauthorized_changed_anims,
            "field_violations": field_violations,
            "unverifiable_runtime_notes": list(effective_intent.get("unverifiable_runtime_notes") or []) if isinstance(effective_intent, dict) else [],
            "acceptance_sheet_path": str(sheet_path) if sheet_path else None,
            "acceptance_sheet_url": f"/api/v1/projects/{pid}/auto-acceptance-sheet.png" if sheet_path else None,
        },
    )
    # Round 5: Hard-block report.ok on baseline block, unauthorized edits, OR field-level whitelist violations!
    if baseline_block is not None:
        report["ok"] = False
        report["all_moves_passed"] = False
        report["code"] = baseline_block["code"]
        rt_blk = report.get("runtime")
        if isinstance(rt_blk, dict):
            rt_blk["status"] = baseline_block.get("status") or "not_run"
            rt_blk["reason"] = str(baseline_block["reason"])
    if field_violations:
        v_str = "；".join(str(v.get("minimal_fix") or v.get("message") or "") for v in field_violations[:4])
        fv_msg = f"检测到字段保护/白名单违规（{v_str}），已阻断验收通过"
        report["ok"] = False
        report["all_moves_passed"] = False
        rt_blk = report.get("runtime")
        if isinstance(rt_blk, dict):
            rt_blk["status"] = "fail"
            rt_blk["reason"] = f"{fv_msg}" + (f"；{rt_blk['reason']}" if rt_blk.get("reason") else "")
    if unauthorized_changed_anims:
        u_str = ", ".join(
            f"#{u['anim_id']} {u.get('name') or ''}".strip() if isinstance(u, dict) else f"#{u}"
            for u in unauthorized_changed_anims
        )
        u_details = "；".join(
            f"#{u['anim_id']} {u.get('reason') or ''}".strip() if isinstance(u, dict) else f"#{u}"
            for u in unauthorized_changed_anims[:3]
        )
        warn_msg = f"检测到未授权改动其他招式（{u_str}：{u_details}），已阻断验收通过"
        report["ok"] = False
        report["all_moves_passed"] = False
        rt_blk = report.get("runtime")
        if isinstance(rt_blk, dict):
            rt_blk["status"] = "fail"
            rt_blk["reason"] = f"{warn_msg}" + (f"；{rt_blk['reason']}" if rt_blk.get("reason") else "")
    # P0-3 (R6-09 / R6-10): Round Target Requirement Coverage Gate!
    # Partial scope, missing target move, unmapped target move, or whiff-only evidence for a damage/hitbox target
    # MUST NEVER pass as a full round acceptance!
    if baseline_block is None and isinstance(effective_intent, dict) and effective_intent.get("target_anim_id") is not None:
        req_aid_g = int(effective_intent["target_anim_id"])
        req_t_asps_g = {str(a).strip().lower() for a in (effective_intent.get("target_aspects") or []) if str(a).strip()}
        for act_g in (effective_intent.get("actions") or []):
            if isinstance(act_g, dict) and act_g.get("aspect"):
                req_t_asps_g.add(str(act_g["aspect"]).strip().lower())
        exec_cases_g = case_results if engine_completed else []
        req_cases_g = [
            c for c in exec_cases_g
            if (c.get("anim_id") is not None and int(c["anim_id"]) == req_aid_g)
            or (c.get("expected_anim") is not None and int(c["expected_anim"]) == req_aid_g)
        ]
        req_hit_cases_g = [c for c in req_cases_g if c.get("kind") == "move_hit_damage"]
        req_unmapped_g = [c for c in req_cases_g if c.get("kind") == "unmapped_manual_required"]
        cov_issues: list[str] = []
        cov_code: str | None = None
        cov_rt_status = "inconclusive"

        if eff_scope == "focused_partial":
            cov_code = "partial_scope_not_round_pass"
            cov_rt_status = "not_run" if not req_cases_g else "inconclusive"
            cov_issues.append(
                f"本次仅执行局部招式检查（scope=focused_partial, focus=#{focus_anim_id}），"
                f"{'未覆盖' if not req_cases_g else '仅局部抽查'}本轮确认目标 #{req_aid_g}，不可判定整轮达标"
            )
        elif req_unmapped_g:
            cov_code = "target_move_unmapped"
            cov_rt_status = "not_run"
            cov_issues.append(f"本轮目标动作 #{req_aid_g} 尚无自动输入映射（需手动实机验证），不可自动判绿")
        elif run_emulator and engine_completed and not req_cases_g:
            cov_code = "missing_target_move_evidence"
            cov_rt_status = "not_run"
            cov_issues.append(f"本轮确认目标动作 #{req_aid_g} 未被实机验收执行，不可判定整轮通过")
        elif run_emulator and engine_completed and (bool(req_t_asps_g & {"damage", "hitbox"}) and not req_hit_cases_g):
            cov_code = "missing_hit_evidence"
            cov_rt_status = "inconclusive"
            cov_issues.append(f"本轮目标动作 #{req_aid_g} 涉及伤害/判定目标，但缺少校准命中伤害实测（仅挥空记录不可判绿）")

        if cov_issues:
            report["ok"] = False
            report["all_moves_passed"] = False
            report["code"] = report.get("code") or cov_code
            rt_blk = report.get("runtime")
            if isinstance(rt_blk, dict):
                if rt_blk.get("status") == "pass":
                    rt_blk["status"] = cov_rt_status
                joined_cov = "；".join(cov_issues)
                rt_blk["reason"] = joined_cov + (f"；{rt_blk['reason']}" if rt_blk.get("reason") else "")
                rt_cov = rt_blk.get("coverage")
                if isinstance(rt_cov, dict):
                    rt_cov["round_target_covered"] = False
                    rt_cov["missing_target_reasons"] = cov_issues

    # Never overwrite a valid project's saved acceptance report with a cross-project mismatch error!
    if not (baseline_block and baseline_block.get("code") == "baseline_project_mismatch"):
        save_acceptance_report(project_dir(pid), report)
    return report


def run_calibrated_move_compare(
    pid: str,
    anim_id: int,
    *,
    backend_preference: str = "native_libretro",
    opponent_slot: int | None = None,
    base_rom: str | Path | None = None,
    preserve_damage: bool = True,
    capture_burst_frames: int = 0,
    timeout_sec: int = 90,
) -> dict[str, Any]:
    """Run direct calibrated baseline-vs-candidate runtime comparison for one animation (R02/R03/L04)."""
    from .acceptance_engine import probe_runtime_backends
    from .project_io import get_project_revision
    from .scenario_engine import ANIM_INPUT_MAP, _P2_HIT_REACTION_STATES, evaluate_scenario_trace

    aid = int(anim_id)
    spec = ANIM_INPUT_MAP.get(aid)
    if spec is None:
        return {
            "ok": False,
            "status": "not_run",
            "anim_id": aid,
            "error": f"动作 #{aid} 尚无可靠自动输入映射，需手动实机验证",
        }
    proj = load_project_json(pid)
    rev = get_project_revision(pid, proj)["revision"]
    is_vanilla = proj.get("project_kind") == "vanilla_mod" and proj.get("vanilla_slot") is not None
    if backend_preference == "bizhawk":
        return {
            "ok": False,
            "status": "not_run",
            "code": "bizhawk_retired",
            "anim_id": aid,
            "error": "BizHawk 后端已彻底停用，请改用原生纯内存后端 native_libretro",
        }
    probe = probe_runtime_backends(base_rom=base_rom)
    use_native = backend_preference in ("native_libretro", "auto") and bool(probe.get("native_libretro_ok"))
    if use_native:
        from .native_runner import run_native_scenarios

        runner_fn = run_native_scenarios
        backend = "native_libretro"
    else:
        return {"ok": False, "status": "not_run", "anim_id": aid, "error": "缺少实机运行后端 (native_libretro)"}

    macro = str(spec["macro"])
    probes = list(spec.get("probe_distances") or [60, 56, 52, 48, 44, 68, 40, 36])
    shot_dir = (project_dir(pid) / "build" / f"compare_anim_{aid}_{rev}").resolve()
    shot_dir.mkdir(parents=True, exist_ok=True)

    whiff_sc: dict[str, Any] = {
        "case_id": f"cmp_{aid}_whiff",
        "name": f"cmp_{aid}_whiff",
        "kind": "move_whiff_timing",
        "expected_anim": aid,
        "distance": 160,
        "p1_input": macro,
        "observe_frames": 85,
        "capture_frame_burst": int(capture_burst_frames) if backend == "native_libretro" else 0,
    }
    base_hit_tr: dict[str, Any] | None = None
    base_whiff_tr: dict[str, Any] | None = None
    probe_history: list[dict[str, Any]] = []
    cal_dist = probes[0]

    if is_vanilla:
        b_scs = [
            {
                "case_id": f"b_d{d}",
                "name": f"b_d{d}",
                "distance": int(d),
                "p1_input": macro,
                "observe_frames": 55,
            }
            for d in probes[:5]
        ] + [whiff_sc]
        b_res = runner_fn(
            pid,
            scenarios=b_scs,
            opponent_slot=opponent_slot,
            screenshot_dir=shot_dir / "baseline",
            base_rom=base_rom,
            timeout_sec=timeout_sec,
            vanilla_baseline=True,
        )
        b_map = {str(s.get("case_id") or s.get("name")): s for s in (b_res.get("scenarios") or [])}
        base_whiff_tr = b_map.get(whiff_sc["case_id"])
        for d in probes[:5]:
            tr = b_map.get(f"b_d{d}")
            if tr is None:
                continue
            anims = {int(x) for x in (tr.get("p1_anims_seen") or [])}
            p2_st = {str(x) for x in (tr.get("p2_states_seen") or [])}
            ok_h = bool(aid in anims and int(tr.get("p2_hit_drops", 0)) > 0 and int(tr.get("p2_damage_dealt", 0)) > 0 and bool(p2_st & _P2_HIT_REACTION_STATES))
            probe_history.append({
                "distance": int(d),
                "hit": ok_h,
                "p2_damage_dealt": int(tr.get("p2_damage_dealt", 0)),
                "p2_hit_drops": int(tr.get("p2_hit_drops", 0)),
                "p2_states_seen": sorted(p2_st),
            })
            if ok_h and base_hit_tr is None:
                cal_dist = int(d)
                base_hit_tr = tr

    hit_sc: dict[str, Any] = {
        "case_id": f"cmp_{aid}_hit",
        "name": f"cmp_{aid}_hit",
        "kind": "move_hit_damage",
        "expected_anim": aid,
        "distance": cal_dist,
        "calibrated_distance": cal_dist,
        "preserve_damage": preserve_damage,
        "p1_input": macro,
        "observe_frames": 75,
    }
    c_res = runner_fn(
        pid,
        scenarios=[whiff_sc, hit_sc],
        opponent_slot=opponent_slot,
        screenshot_dir=shot_dir / "candidate",
        base_rom=base_rom,
        timeout_sec=timeout_sec,
    )
    c_map = {str(s.get("case_id") or s.get("name")): s for s in (c_res.get("scenarios") or [])}
    c_whiff = c_map.get(whiff_sc["case_id"]) or {}
    c_hit = c_map.get(hit_sc["case_id"]) or {}
    c_hit["calibrated_distance"] = cal_dist
    c_hit["probe_history"] = probe_history

    ev_whiff = evaluate_scenario_trace(whiff_sc, c_whiff, baseline_trace=base_whiff_tr)
    ev_hit = evaluate_scenario_trace(hit_sc, c_hit, baseline_trace=base_hit_tr)
    return {
        "ok": bool(ev_whiff.get("passed") and ev_hit.get("passed")),
        "project_id": pid,
        "revision": rev,
        "anim_id": aid,
        "backend": backend,
        "calibrated_distance": cal_dist,
        "probe_history": probe_history,
        "whiff": ev_whiff,
        "hit": ev_hit,
        "baseline_whiff_burst": (base_whiff_tr or {}).get("burst_frames") or [],
        "candidate_whiff_burst": c_whiff.get("burst_frames") or [],
    }
