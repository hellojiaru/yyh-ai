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
    """Compile a declarative input string (chainable via `;`) OR raw frame list into BizHawk pad frames."""
    if spec is None:
        return []
    if isinstance(spec, list):
        out: list[dict[str, bool]] = []
        for fr in spec:
            if isinstance(fr, dict):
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
) -> dict[str, Any]:
    """Run 1..12 declarative combat scenarios on real headless BizHawk strictly via in-RAM `.yyhpatch`.

    v2.0 Upgrades:
      - `opponent_mod_id`: natively mount a second Character Studio Mod on P2 for Dual-Mod verification!
      - Per-scenario clean savestate reload: eliminates KO/knockdown/residual-projectile cross-contamination!
      - Per-state & per-animation frame counts (`p1_state_frame_counts`, `p1_anim_frame_counts`, `p2_states_seen`)
        plus VDP scanline pixel occupancy peak estimate (`max_scanline_est_px`).
    Zero modified `.md` ROMs are ever written to disk.
    """
    if not EMU_EXE.exists() or not BUILD_STATE.exists():
        raise FileNotFoundError("未找到 BizHawk (emulator/EmuHawk.exe) 或训练场存档 (states/live/build_2p.state)")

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
    if len(raw_scenarios) > 12:
        raise ValueError(f"单次 bizhawk-test 最多支持 12 个场景（当前 {len(raw_scenarios)} 个）")

    # Screenshot directory (persisted so caller / Vision Agents can `read_file` PNGs!)
    if screenshot_dir is not None:
        shot_root = Path(screenshot_dir).resolve()
    else:
        shot_root = (project_dir(pid) / "build" / "bizhawk_shots").resolve()
    shot_root.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix=f"yyh_bh_{pid}_") as td:
        stage_dir = Path(td)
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
            dist = max(48, min(260, int(sc.get("distance", 160))))
            p1_hp = max(1, min(223, int(sc.get("p1_hp", 223))))
            p1_sp = max(0, min(223, int(sc.get("p1_sp", 223))))
            p2_hp = max(1, min(223, int(sc.get("p2_hp", 223))))
            p2_sp = max(0, min(223, int(sc.get("p2_sp", 223))))
            obs = max(20, min(480, int(sc.get("observe_frames", 95))))
            p1_delay = max(0, min(180, int(sc.get("p1_delay", 0))))
            trig_dist = sc.get("p1_trigger_on_p2_proj_dist")
            trig_dist_i = int(trig_dist) if trig_dist is not None else -1

            p1_seq = compile_input_macro(sc.get("p1_input"), facing_left=False)
            p2_seq = compile_input_macro(sc.get("p2_input"), facing_left=True)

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
                "name": sname,
                "p1_input": sc.get("p1_input"),
                "p2_input": sc.get("p2_input"),
                "shot_candidates": [s_active, s_mid, s_hit],
            })

        scenarios_lua = "{\n" + ",\n".join(lua_sc_entries) + "\n}"

        lua_code = f"""-- YYH Character Studio v2.0 Multi-Scenario Headless BizHawk Harness (Snapshot-Isolated + Dual-Mod)
local STATE_PATH = "{stage_state.as_posix()}"
local CLEAN_STATE_PATH = "{clean_state.as_posix()}"
local MOD_PATCH_PATH = "{patch_path.as_posix()}"
local RES_PATH = "{res_json.as_posix()}"
local P1_ROM_IDX = {p1_rom_idx}
local P2_ROM_IDX = {p2_rom_idx}
local SCENARIOS = {scenarios_lua}

local function apply_yyhpatch_in_ram(patch_path)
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
  local peak_subs = 0
  local peak_snap = nil
  local peak_frame = -1
  local mid_snap = nil
  local z80_frames = 0
  local crashed = false
  local crash_pc = 0
  local reflected = false
  local p2_proj_was_enemy = {{}}

  local p1_started = (sc.trig_dist < 0 and sc.p1_delay == 0)
  local p1_idx = 1
  local p2_idx = 1
  local shot_a_done, shot_m_done, shot_h_done = false, false, false
  local active_frame = -1

  local total_frames = math.max(#sc.p1_seq, #sc.p2_seq) + sc.obs
  for f = 1, total_frames do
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
      last_p2_hp = hp2
      if not shot_h_done then client.screenshot(sc.shot_hit); shot_h_done = true end
    end
    if hp2 < p2_hp_min then p2_hp_min = hp2 end
  end

  local p1_hp_end = memory.read_s16_be(0xFF8478)
  local p2_hp_end = memory.read_s16_be(0xFF9078)
  sc_jsons[#sc_jsons + 1] = string.format(
    '{{"name":"%s","crashed":%s,"crash_pc":"0x%06X","p1_states_seen":%s,"p1_anims_seen":%s,"p1_state_frame_counts":%s,"p1_anim_frame_counts":%s,"p2_states_seen":%s,"p1_custom_tags_seen":%s,"peak_p1_sub_objs":%d,"max_scanline_est_px":%d,"sub_objs_peak_snap":%s,"sub_objs_mid_snap":%s,"p1_hp_start":%d,"p1_hp_min":%d,"p1_hp_end":%d,"p1_sp_start":%d,"p1_sp_min":%d,"p1_sp_max":%d,"p2_hp_start":%d,"p2_hp_min":%d,"p2_hp_end":%d,"p2_damage_dealt":%d,"p2_hit_drops":%d,"reflected_detected":%s,"z80_voice_frames":%d}}',
    sc.name, tostring(crashed), crash_pc,
    int_set_json(states, true), int_set_json(anims, false),
    counts_json(state_counts, true), counts_json(anim_counts, false),
    int_set_json(p2_states, true), int_set_json(tags, true),
    peak_subs, max_scanline_est, sub_list_json(peak_snap), sub_list_json(mid_snap),
    sc.p1_hp, p1_hp_min, p1_hp_end, sc.p1_sp, p1_sp_min, p1_sp_max,
    sc.p2_hp, p2_hp_min, p2_hp_end, sc.p2_hp - p2_hp_min, p2_hit_drops,
    tostring(reflected), z80_frames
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
