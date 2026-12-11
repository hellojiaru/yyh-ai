# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""100% Compliant Runtime Mod Playtest Launchers for YYH Character Studio.

ZERO Modified ROMs Written to Disk!
Every playtest mode verifies the player's own Official Mega Drive ROM (CRC32 whitelist),
builds ONLY an ephemeral ~180 KB `.yyhpatch` binary delta in `%TEMP%`, and mounts it strictly
IN VOLATILE RAM:
  1. `training`  : BizHawk Training Sandbox (unmodified official ROM + Lua in-RAM `MD CART` soft-patch,
                   [1..7] skill macros, [H] live Hitbox/Hurtbox/Pushbox overlay)
  2. `hd_client` : Native OpenGL 3.3 L3 HD-2D Client (`yyh_hd.dll --rom <official> --mod-patch <delta>`)
  3. `vs_ai`     : Official AI Launcher (`scripts/play_vs_ai.py --char-mod <staged.yyhchar>`)
"""
from __future__ import annotations

import json
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from .m68k_parametric import SKILL_ORDER, normalize_skills_commands
from .mod_patcher import (
    ROM_FIGHTER_SLOTS,
    build_multi_mod_runtime_patch,
    build_runtime_mod_patch_from_project,
    install_project_as_char_mod,
    verify_official_rom,
)
from .project_io import REPO_DIR, export_yyhchar_bytes, load_project_json, sanitize_project_id

EMU_EXE = REPO_DIR / "emulator" / "EmuHawk.exe"
BASE_CFG = REPO_DIR / "emulator" / "yyh_play_config.ini"
BUILD_STATE = REPO_DIR / "states" / "live" / "build_2p.state"
try:
    from scripts.platform_runtime import resolve_hd_client_lib as _resolve_hd_lib
    HD_DLL = _resolve_hd_lib(REPO_DIR)
except Exception:
    HD_DLL = REPO_DIR / "hd_client" / "bin" / ("yyh_hd.dll" if sys.platform == "win32" else ("libyyh_hd.dylib" if sys.platform == "darwin" else "libyyh_hd.so"))


def _has_bizhawk_sandbox() -> bool:
    return sys.platform == "win32" and EMU_EXE.is_file() and BUILD_STATE.is_file() and BASE_CFG.is_file()


def _visible_win32_popen_kwargs() -> dict[str, Any]:
    """Ensure interactive playtest windows ALWAYS open visible (SW_SHOWNORMAL), defeating inherited SW_HIDE."""
    if sys.platform != "win32":
        return {}
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 1  # SW_SHOWNORMAL
    return {
        "startupinfo": si,
        "creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    }


def _interactive_python_exe() -> str:
    py = Path(sys.executable)
    if sys.platform == "win32":
        pyw = py.with_name("pythonw.exe")
        if pyw.is_file():
            return str(pyw)
    return str(py)


def _make_hd_dll_runner_code(cli_args: list[str]) -> str:
    args_bytes_lit = ", ".join(repr(str(a).encode("utf-8")) for a in cli_args)
    return (
        "import ctypes, os, sys; "
        f"dll_dir = {str(HD_DLL.parent)!r}; "
        f"dll_path = {str(HD_DLL)!r}; "
        "os.add_dll_directory(dll_dir) if hasattr(os, 'add_dll_directory') else None; "
        "lib = ctypes.CDLL(dll_path); "
        "lib.yyh_hd_run_cli.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_char_p)]; "
        "lib.yyh_hd_run_cli.restype = ctypes.c_int; "
        f"args = [{args_bytes_lit}]; "
        "arr = (ctypes.c_char_p * len(args))(*args); "
        "sys.exit(lib.yyh_hd_run_cli(len(args), arr))"
    )


def _resolve_enabled_hd_packs_arg() -> str:
    try:
        settings_p = REPO_DIR / "user_settings.json"
        if not settings_p.is_file():
            return ""
        us = json.loads(settings_p.read_text(encoding="utf-8"))
        en_ids = us.get("enabled_hd_packs") or []
        ord_ids = us.get("hd_pack_order") or []
        hd_root = REPO_DIR / "hd_packs"
        if not (hd_root.is_dir() and en_ids):
            return ""
        valid_dirs = []
        for pid_hd in en_ids:
            d_hd = hd_root / str(pid_hd)
            if d_hd.is_dir():
                pr = 100
                pj = d_hd / "pack.json"
                if pj.is_file():
                    try:
                        pr = int(json.loads(pj.read_text(encoding="utf-8")).get("priority", 100))
                    except Exception:
                        pass
                valid_dirs.append((str(pid_hd), pr, d_hd.resolve()))
        rank = {str(x): i for i, x in enumerate(ord_ids)}
        valid_dirs.sort(key=lambda t: (rank.get(t[0], 9999), -t[1], t[0].lower()))
        return ";".join(str(t[2]) for t in valid_dirs)
    except Exception:
        return ""


def _stage_unmodified_official_rom_ascii(rom_info: dict[str, Any]) -> Path:
    """Copy the player's UNMODIFIED verified official ROM to a pure-ASCII temp path for BizHawk
    (exact byte-for-byte official ROM, never patched on disk!)."""
    dst = Path(tempfile.gettempdir()) / f"yyh_active_rom_{rom_info['crc32']}.md"
    raw = rom_info["bytes"]
    if (not dst.exists()) or dst.stat().st_size != len(raw):
        dst.write_bytes(raw)
    return dst


def _build_training_config(stage_dir: Path, sound_on: bool = True) -> Path:
    cfg_out = stage_dir / "studio_training_config.ini"
    raw = BASE_CFG.read_text(encoding="utf-8", errors="ignore")
    try:
        cfg = json.loads(raw)
        cfg["SoundEnabled"] = sound_on
        cfg["SoundEnabledNormal"] = sound_on
        if isinstance(cfg.get("TargetZoomFactors"), dict):
            cfg["TargetZoomFactors"]["GEN"] = 3
        hk = cfg.get("HotkeyBindings")
        if isinstance(hk, list):
            for item in hk:
                if not isinstance(item, dict):
                    continue
                disp = str(item.get("DisplayName", ""))
                bval = str(item.get("Bindings", ""))
                if disp.startswith(("Select State", "Save State", "Load State")):
                    parts = [p.strip() for p in bval.split(",") if p.strip()]
                    kept = [p for p in parts if not any(k in p for k in ("Number", "Keypad", "D0", "D1", "D2", "D3", "D4", "D5", "D6", "D7", "D8", "D9"))]
                    item["Bindings"] = ", ".join(kept)
        cfg_out.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    except Exception:
        txt = raw.replace('"SoundEnabled": false', f'"SoundEnabled": {"true" if sound_on else "false"}')
        cfg_out.write_text(txt, encoding="utf-8")
    return cfg_out


def _build_lua_skill_cmds_table(skills: dict[str, Any] | None) -> str:
    """Serialize the project's normalized 7-skill custom commands into a compact Lua table."""
    cfg = normalize_skills_commands(skills)
    short_names = {
        "rush_combo": "Rush Combo",
        "ground_projectile": "Projectile",
        "air_barrage": "Air Barrage",
        "sky_strike": "Sky Strike",
        "blink_clones": "Blink Clones",
        "fusion_heal": "Fusion Heal",
        "super_storm": "Ultimate Super",
    }
    rows = []
    for idx, key in enumerate(SKILL_ORDER, start=1):
        sk = cfg[key]
        lbl = short_names.get(key, key)
        mot = str(sk["cmd_motion"]).replace('"', "")
        btn = str(sk["cmd_button"]).replace('"', "")
        disp = str(sk["input"]).replace('"', "'").replace("\\", "")
        en = "true" if sk.get("enabled", True) else "false"
        is_air = "true" if key == "air_barrage" else "false"
        is_sup = "true" if sk.get("require_low_hp", key == "super_storm") else "false"
        rows.append(
            f'  [{idx}] = {{ key="{key}", label="{lbl}", mot="{mot}", btn="{btn}", disp="{disp}", en={en}, air={is_air}, sup={is_sup} }},'
        )
    return "{\n" + "\n".join(rows) + "\n}"


def _write_studio_training_lua(
    stage_dir: Path,
    state_path: Path,
    patch_path: Path,
    char_title: str,
    smoke_frames: int = 0,
    skills: dict[str, Any] | None = None,
    p1_rom_idx: int = 4,
    smoke_skill_idx: int = 2,
    p2_rom_idx: int | None = None,
    p2_label: str = "",
) -> Path:
    lua_path = stage_dir / "studio_training.lua"
    state_lua = str(state_path).replace("\\", "/")
    patch_lua = str(patch_path).replace("\\", "/")
    smoke_log = str(stage_dir / "smoke_result.json").replace("\\", "/")
    safe_title = char_title.replace('"', "'").replace("\\", "")
    skill_cmds_lua = _build_lua_skill_cmds_table(skills)

    lua = r"""-- YYH Character Studio Live Training Sandbox + In-RAM Mod Soft-Patch + Real-Time Hitbox Overlay
local STATE_PATH = "__STATE_PATH__"
local MOD_PATCH_PATH = "__MOD_PATCH_PATH__"
local SMOKE_FRAMES = __SMOKE_FRAMES__
local SMOKE_LOG = "__SMOKE_LOG__"
local CHAR_TITLE = "__CHAR_TITLE__"

-- Pure in-RAM .yyhpatch Mod Loader on BizHawk 'MD CART' domain (ZERO modified ROM on disk!)
local function apply_yyhpatch_in_ram(patch_path)
  if not patch_path or patch_path == "" then return true end
  local f = io.open(patch_path, "rb")
  if not f then return false end
  local data = f:read("*a")
  f:close()
  if not data or #data < 16 or data:sub(1, 4) ~= "YYHP" then return false end
  local function u32_le(p)
    local b1, b2, b3, b4 = data:byte(p, p + 3)
    return b1 + b2 * 256 + b3 * 65536 + b4 * 16777216
  end
  local function u32_be(p)
    local b1, b2, b3, b4 = data:byte(p, p + 3)
    return b1 * 16777216 + b2 * 65536 + b3 * 256 + b4
  end
  local ver = u32_le(5)
  local n_chunks = u32_le(13)
  if ver ~= 1 then return false end
  memory.usememorydomain("MD CART")
  local pos = 17
  for _ = 1, n_chunks do
    local off = u32_le(pos)
    local clen = u32_le(pos + 4)
    pos = pos + 8
    local i = 0
    while i + 4 <= clen do
      memory.write_u32_be(off + i, u32_be(pos + i))
      i = i + 4
    end
    while i < clen do
      memory.write_u8(off + i, data:byte(pos + i))
      i = i + 1
    end
    pos = pos + clen
  end
  memory.usememorydomain("M68K BUS")
  return true
end

apply_yyhpatch_in_ram(MOD_PATCH_PATH)
memory.usememorydomain("M68K BUS")

local EMPTY = { Up=false, Down=false, Left=false, Right=false, A=false, B=false, C=false, X=false, Y=false, Z=false, Start=false, Mode=false }

local OPPONENTS = {
  {2, "Kurama"},
  {5, "Hiei"},
  {6, "Sensui"},
  {3, "Kuwabara"},
  {1, "Genkai"},
  {11, "Toguro"},
  {4, "Yusuke"},
}
local P1_ROM_IDX = __P1_ROM_IDX__
local P2_FORCED_ROM_IDX = __P2_FORCED_ROM_IDX__
local P2_FORCED_LABEL = "__P2_FORCED_LABEL__"
local SMOKE_SKILL_IDX = __SMOKE_SKILL_IDX__
local opp_idx = 1
if P2_FORCED_ROM_IDX > 0 then
  table.insert(OPPONENTS, 1, {P2_FORCED_ROM_IDX, P2_FORCED_LABEL ~= "" and P2_FORCED_LABEL or "P2 Mod"})
  opp_idx = 1
elseif OPPONENTS[opp_idx][1] == P1_ROM_IDX then
  opp_idx = 2
end
local DUMMY_MODES = {"STAND", "GUARD", "JUMP"}
local dummy_mode_idx = 1
local show_hitboxes = true

local macro_seq = nil
local macro_f = 0
local macro_len = 0
local macro_name = "READY"
local banner_timer = 0
local last_combo_dmg = 0
local cur_min_p2hp = 223
local p2_idle_frames = 0
local prev_keys = {}

local function key_edge(keys, aliases)
  for _, k in ipairs(aliases) do
    if keys[k] and not prev_keys[k] then return true end
  end
  return false
end

local function load_match(p2_slot, stage_id)
  emu.limitframerate(false)
  savestate.load(STATE_PATH)
  apply_yyhpatch_in_ram(MOD_PATCH_PATH)
  local p1_slot = P1_ROM_IDX
  local p2_pal = (p2_slot == p1_slot) and 1 or 0
  memory.write_u8(0xFFA100, p1_slot); memory.write_u8(0xFFA103, p2_slot)
  memory.write_u8(0xFFA108, 0);       memory.write_u8(0xFFA10B, p2_pal)
  memory.write_u8(0xFFA10C, 1);       memory.write_u8(0xFFA10F, 2)
  memory.write_u8(0xFFA110, p1_slot); memory.write_u8(0xFFA111, p2_slot)
  memory.write_u8(0xFFA114, 0);       memory.write_u8(0xFFA115, p2_pal)
  memory.write_u8(0xFFA140, p1_slot); memory.write_u8(0xFFA141, p2_slot)
  memory.write_u8(0xFFA160, 0);       memory.write_u8(0xFFA161, p2_pal)
  memory.write_u8(0xFFA061, stage_id or 6)

  for _ = 1, 320 do
    joypad.set(EMPTY, 1); joypad.set(EMPTY, 2); emu.frameadvance()
    if memory.read_u16_be(0xFF8404) == 0x100 and memory.read_u16_be(0xFF9004) == 0x100 and memory.read_s16_be(0xFF8478) == 223 then
      break
    end
  end
  for _ = 1, 268 do
    memory.write_u8(0xFF9076, 1); memory.write_u8(0xFF8476, 0)
    joypad.set(EMPTY, 1); joypad.set(EMPTY, 2); emu.frameadvance()
  end
  memory.write_u16_be(0xFF8440, 944); memory.write_u16_be(0xFF9040, 1072)
  memory.write_u8(0xFF8461, 0);       memory.write_u8(0xFF9061, 1)
  memory.write_u16_be(0xFF8478, 223); memory.write_u16_be(0xFF847A, 223); memory.write_u16_be(0xFF84B8, 223)
  memory.write_u16_be(0xFF9078, 223); memory.write_u16_be(0xFF907A, 223)
  cur_min_p2hp = 223
  p2_idle_frames = 0
  macro_seq = nil
  if SMOKE_FRAMES <= 0 then
    emu.limitframerate(true)
  end
end

local function dir_key(facing_left, fwd)
  if fwd then return facing_left and "Left" or "Right" end
  return facing_left and "Right" or "Left"
end

local function start_macro(name, seq)
  macro_name = name
  macro_seq = seq
  macro_f = 1
  macro_len = #seq
  banner_timer = 90
end

local SKILL_CMDS = __SKILL_CMDS__

local function build_cmd_macro(mot, btn, fl, is_air)
  local fk = dir_key(fl, true)
  local bk = dir_key(fl, false)
  local atk = (btn == "A") and "A" or ((btn == "C") and "C" or "B")
  local seq = {}
  local function push(t) seq[#seq + 1] = t end

  if is_air then
    push({Up=true, [fk]=true}); push({Up=true}); push({Up=true})
    for _ = 1, 5 do push({}) end
  end

  if mot == "mash" then
    local mbtn = (btn == "B") and "B" or "A"
    for i = 1, 16 do push((i % 2 == 1) and {[mbtn]=true} or {}) end
    return seq
  elseif mot == "ab" then
    push({}); push({A=true, B=true}); push({A=true, B=true}); push({A=true, B=true})
    return seq
  elseif mot == "charge_28" then
    for _ = 1, 34 do push({Down=true}) end
    push({Up=true, [atk]=true}); push({Up=true, [atk]=true})
    return seq
  end

  local d = {
    ["236"]    = {{Down=true}, {Down=true,[fk]=true}, {[fk]=true}},
    ["632"]    = {{[fk]=true}, {Down=true,[fk]=true}, {Down=true}},
    ["214"]    = {{Down=true}, {Down=true,[bk]=true}, {[bk]=true}},
    ["22"]     = {{Down=true}, {}, {Down=true}},
    ["28"]     = {{Down=true}, {Up=true}},
    ["88"]     = {{Up=true}, {}, {Up=true}},
    ["33"]     = {{Down=true,[fk]=true}, {}, {Down=true,[fk]=true}},
    ["46"]     = {{[bk]=true}, {[fk]=true}},
    ["64"]     = {{[fk]=true}, {[bk]=true}},
    ["626"]    = {{[fk]=true}, {Down=true}, {[fk]=true}},
    ["262"]    = {{Down=true}, {[fk]=true}, {Down=true}},
    ["226"]    = {{Down=true}, {}, {Down=true}, {[fk]=true}},
    ["622"]    = {{[fk]=true}, {Down=true}, {}, {Down=true}},
    ["268"]    = {{Down=true}, {[fk]=true}, {Up=true}},
    ["628"]    = {{[fk]=true}, {Down=true}, {Up=true}},
    ["269"]    = {{Down=true}, {[fk]=true}, {Up=true,[fk]=true}},
    ["426"]    = {{[bk]=true}, {Down=true}, {[fk]=true}},
    ["624"]    = {{[fk]=true}, {Down=true}, {[bk]=true}},
    ["2626"]   = {{Down=true}, {[fk]=true}, {Down=true}, {[fk]=true}},
    ["6262"]   = {{[fk]=true}, {Down=true}, {[fk]=true}, {Down=true}},
    ["236236"] = {{Down=true}, {Down=true,[fk]=true}, {[fk]=true}, {Down=true}, {Down=true,[fk]=true}, {[fk]=true}},
  }
  local steps = d[mot] or d["236"]
  for i = 1, #steps do
    push(steps[i])
  end
  local last = steps[#steps]
  local fin = {}
  for k, v in pairs(last) do fin[k] = v end
  fin[atk] = true
  push(fin)
  push(fin)
  return seq
end

local function trigger_macro(idx, fl)
  local sc = SKILL_CMDS[idx]
  if not sc then return end
  if not sc.en then
    macro_name = string.format("[%d] %s (DISABLED)", idx, sc.label)
    banner_timer = 60
    return
  end
  if sc.sup then
    memory.write_u16_be(0xFF8478, 80); memory.write_u16_be(0xFF847A, 80); memory.write_u16_be(0xFF84B8, 223)
  end
  local seq = build_cmd_macro(sc.mot, sc.btn, fl, sc.air)
  start_macro(string.format("[%d] %s (%s)", idx, sc.label, sc.disp), seq)
end

-- Live Hardware Hitbox/Hurtbox/Pushbox Renderer directly from M68K ROM Tables!
local function draw_box(sx, sy, draw_dx, draw_dy, sc, hflip, vflip, b0, b1, b2, b3, col_line, col_fill)
  local hw = (b0 & 0x7F) * sc
  local cx = b1 - 0x80
  if hflip then cx = -cx end
  local hh = b2 * sc
  local cy = b3 - 0x80
  if vflip then cy = -cy end
  local bx_c = sx + (draw_dx + cx) * sc
  local by_c = sy + (draw_dy + cy) * sc
  local x0 = math.floor(bx_c - hw + 0.5)
  local y0 = math.floor(by_c - hh + 0.5)
  local x1 = math.floor(bx_c + hw + 0.5)
  local y1 = math.floor(by_c + hh + 0.5)
  if x1 >= 0 and x0 < 320 and y1 >= 16 and y0 < 208 then
    gui.drawBox(x0, y0, x1, y1, col_line, col_fill)
  end
end

local function draw_fighter_boxes(base, is_sub)
  if memory.read_u16_be(base + 0x04) ~= 0x0100 then return end
  local htbl = memory.read_u32_be(base + 0x8C)
  local atbl = memory.read_u32_be(base + 0x50)
  if htbl < 0x10000 or atbl < 0x10000 then return end
  local mot = memory.read_u8(base + 0x5F)
  local aidx = memory.read_u8(base + 0x59)
  local aoff = memory.read_u16_be(atbl + mot * 2)
  local hb_slot = memory.read_u8(atbl + aoff + aidx * 8 + 1)
  local flg = memory.read_u8(htbl + hb_slot * 4)
  local off = memory.read_u16_be(htbl + hb_slot * 4 + 2)
  if flg == 0 or off >= 0x4000 then return end

  local sx = memory.read_s16_be(base + 0x08) - 128
  local sy = memory.read_s16_be(base + 0x0C) - 128
  local draw_dx = memory.read_s16_be(base + 0x28)
  local draw_dy = memory.read_s16_be(base + 0x2A)
  local sc_raw = memory.read_u16_be(base + 0x3E)
  local sc = (sc_raw >= 0x80 and sc_raw <= 0x140) and (sc_raw / 256.0) or 1.0
  local attr_hi = memory.read_u8(base + 0x24)
  local hflip = (attr_hi & 0x08) ~= 0
  local vflip = (attr_hi & 0x10) ~= 0
  local p = htbl + off

  local function read_list(col_l, col_f)
    for _ = 1, 6 do
      local b0 = memory.read_u8(p); local b1 = memory.read_u8(p+1)
      local b2 = memory.read_u8(p+2); local b3 = memory.read_u8(p+3)
      p = p + 4
      draw_box(sx, sy, draw_dx, draw_dy, sc, hflip, vflip, b0, b1, b2, b3, col_l, col_f)
      if (b0 & 0x80) ~= 0 then break end
    end
  end

  if (flg & 0x40) ~= 0 then
    p = p + 4
    read_list(is_sub and 0xFFFF6622 or 0xFFFF3344, is_sub and 0x55FF6622 or 0x55FF2233)
  end
  if (flg & 0x20) ~= 0 then
    read_list(0xAAFFDD33, 0x20FFDD33)
  end
  if (flg & 0x10) ~= 0 then
    read_list(0xDD33AAFF, 0x302288FF)
  end
  if (flg & 0x08) ~= 0 and (not is_sub) then
    local b0 = memory.read_u8(p); local b1 = memory.read_u8(p+1)
    local b2 = memory.read_u8(p+2); local b3 = memory.read_u8(p+3)
    draw_box(sx, sy, draw_dx, draw_dy, sc, hflip, vflip, b0, b1, b2, b3, 0xCC33EE88, 0x2022DD77)
  end
end

load_match(OPPONENTS[opp_idx][1], 6)

local frame_cnt = 0
local smoke_dmg = 0
local smoke_hb_ptr = memory.read_u32_be(0xFF848C)
local smoke_z80_voice_frames = 0
local smoke_crashed = false
local smoke_crash_pc = 0

if SMOKE_FRAMES > 0 then
  local seen_vec = {}
  for v = 2, 9 do
    local addr = memory.read_u32_be(v * 4)
    if addr > 0 and addr < 0x300000 and not seen_vec[addr] then
      seen_vec[addr] = true
      event.onmemoryexecute(function()
        if not smoke_crashed then
          smoke_crashed = true
          smoke_crash_pc = emu.getregister("M68K PC")
        end
      end, addr)
    end
  end
end

while true do
  frame_cnt = frame_cnt + 1
  memory.write_u8(0xFF8476, 0)
  memory.write_u8(0xFF9076, 1)

  memory.write_u16_be(0xFF84B8, 223)
  if memory.read_s16_be(0xFF8478) < 40 then
    memory.write_u16_be(0xFF8478, 223); memory.write_u16_be(0xFF847A, 223)
  end

  local p2hp = memory.read_s16_be(0xFF9078)
  local p2st = memory.read_u8(0xFF905D)
  if p2hp < cur_min_p2hp then
    cur_min_p2hp = p2hp
    last_combo_dmg = 223 - cur_min_p2hp
    if last_combo_dmg > smoke_dmg then smoke_dmg = last_combo_dmg end
    p2_idle_frames = 0
  end
  if p2hp < 40 then
    memory.write_u16_be(0xFF9078, 223); memory.write_u16_be(0xFF907A, 223)
  elseif p2hp < 223 and p2st == 0 then
    p2_idle_frames = p2_idle_frames + 1
    if p2_idle_frames >= 55 then
      memory.write_u16_be(0xFF9078, 223); memory.write_u16_be(0xFF907A, 223)
      cur_min_p2hp = 223; p2_idle_frames = 0
    end
  end

  local keys = input.get()
  local fl = (memory.read_u8(0xFF8461) & 1) ~= 0

  if SMOKE_FRAMES > 0 then
    memory.usememorydomain("Z80 RAM")
    local zb0 = memory.read_u8(0x1F80)
    local zb1 = memory.read_u8(0x1F81)
    if memory.read_u8(0x1F87) ~= 0 and zb0 == 0x2E and zb1 == 0x00 then
      smoke_z80_voice_frames = smoke_z80_voice_frames + 1
    end
    memory.usememorydomain("M68K BUS")

    if frame_cnt == 8 then
      memory.write_u16_be(0xFF8440, 1026); memory.write_u16_be(0xFF9040, 1068)
      joypad.set({A=true}, 1)
    elseif frame_cnt == 9 then
      joypad.set({A=true}, 1)
    elseif frame_cnt == 35 then
      memory.write_u16_be(0xFF8440, 944); memory.write_u16_be(0xFF9040, 1072)
      memory.write_u8(0xFF8461, 0); memory.write_u8(0xFF9061, 1)
      if SMOKE_SKILL_IDX > 0 then
        trigger_macro(SMOKE_SKILL_IDX, false)
      else
        -- Pure vanilla balance mod: test native 236+B move
        start_macro("[NATIVE] 236+B", build_cmd_macro("236", "B", false, false))
      end
    elseif frame_cnt >= SMOKE_FRAMES or smoke_crashed then
      local f = io.open(SMOKE_LOG, "w")
      if f then
        f:write(string.format('{"ok":%s,"crashed":%s,"crash_pc":"0x%06X","frames":%d,"hitbox_ptr":"0x%08X","p1_hp":%d,"max_combo_dmg":%d,"z80_voice_frames":%d}',
          tostring(not smoke_crashed), tostring(smoke_crashed), smoke_crash_pc,
          frame_cnt, smoke_hb_ptr, memory.read_s16_be(0xFF8478), smoke_dmg, smoke_z80_voice_frames))
        f:close()
      end
      client.exit()
      break
    end
  else
    if key_edge(keys, {"H"}) then show_hitboxes = not show_hitboxes; banner_timer = 60; macro_name = show_hitboxes and "HITBOX: ON" or "HITBOX: OFF" end
    if key_edge(keys, {"Number1", "D1"}) then trigger_macro(1, fl) end
    if key_edge(keys, {"Number2", "D2"}) then trigger_macro(2, fl) end
    if key_edge(keys, {"Number3", "D3"}) then trigger_macro(3, fl) end
    if key_edge(keys, {"Number4", "D4"}) then trigger_macro(4, fl) end
    if key_edge(keys, {"Number5", "D5"}) then trigger_macro(5, fl) end
    if key_edge(keys, {"Number6", "D6"}) then trigger_macro(6, fl) end
    if key_edge(keys, {"Number7", "D7"}) then trigger_macro(7, fl) end
    if key_edge(keys, {"Number8", "D8"}) then
      opp_idx = (opp_idx % #OPPONENTS) + 1
      load_match(OPPONENTS[opp_idx][1], 6)
    end
    if key_edge(keys, {"Number9", "D9"}) then
      dummy_mode_idx = (dummy_mode_idx % #DUMMY_MODES) + 1
      macro_name = "DUMMY: " .. DUMMY_MODES[dummy_mode_idx]; banner_timer = 60
    end
    if key_edge(keys, {"R", "Number0", "D0"}) then
      memory.write_u16_be(0xFF8440, 944); memory.write_u16_be(0xFF9040, 1072)
      memory.write_u16_be(0xFF8478, 223); memory.write_u16_be(0xFF847A, 223)
      memory.write_u16_be(0xFF9078, 223); memory.write_u16_be(0xFF907A, 223)
      cur_min_p2hp = 223; last_combo_dmg = 0
    end
  end
  prev_keys = keys

  if macro_seq ~= nil then
    local inp = { Up=false, Down=false, Left=false, Right=false, A=false, B=false, C=false, X=false, Y=false, Z=false, Start=false, Mode=false }
    for k, v in pairs(macro_seq[macro_f]) do inp[k] = v end
    joypad.set(inp, 1)
    macro_f = macro_f + 1
    if macro_f > macro_len then macro_seq = nil end
  end

  local dm = DUMMY_MODES[dummy_mode_idx]
  if dm == "GUARD" then
    joypad.set({ Up=false, Down=false, Left=false, Right=false, A=false, B=false, C=true, X=false, Y=false, Z=false, Start=false, Mode=false }, 2)
  elseif dm == "JUMP" then
    local ju = ((frame_cnt % 48) < 6)
    joypad.set({ Up=ju, Down=false, Left=false, Right=false, A=false, B=false, C=false, X=false, Y=false, Z=false, Start=false, Mode=false }, 2)
  else
    joypad.set(EMPTY, 2)
  end

  if show_hitboxes then
    for _, fb in ipairs({0xFF8400, 0xFF9000}) do
      draw_fighter_boxes(fb, false)
      for sub = 1, 3 do draw_fighter_boxes(fb + sub * 0x100, true) end
    end
  end

  gui.text(4, 4, string.format("STUDIO: %s | VS %s [%s] | DMG:%d | [H]Box:%s",
    CHAR_TITLE, OPPONENTS[opp_idx][2], dm, last_combo_dmg, show_hitboxes and "ON" or "OFF"), 0xFFE8F4FF, 0xAA0A1024)
  gui.text(4, 18, "[1-7]Skills  [8]Dummy  [9]Mode  [H]Hitbox  [R]Reset", 0xFFAAD4FF, 0x990A1024)
  if banner_timer > 0 then
    gui.text(4, 34, ">> " .. macro_name, 0xFFFFE066, 0xCC101830)
    banner_timer = banner_timer - 1
  end

  emu.frameadvance()
end
"""
    lua = (
        lua.replace("__STATE_PATH__", state_lua)
        .replace("__MOD_PATCH_PATH__", patch_lua)
        .replace("__SMOKE_FRAMES__", str(int(smoke_frames)))
        .replace("__SMOKE_LOG__", smoke_log)
        .replace("__CHAR_TITLE__", safe_title)
        .replace("__SKILL_CMDS__", skill_cmds_lua)
        .replace("__P1_ROM_IDX__", str(int(p1_rom_idx)))
        .replace("__P2_FORCED_ROM_IDX__", str(int(p2_rom_idx) if p2_rom_idx else 0))
        .replace("__P2_FORCED_LABEL__", (p2_label or "").replace('"', "'").replace("\\", ""))
        .replace("__SMOKE_SKILL_IDX__", str(int(smoke_skill_idx)))
    )
    lua_path.write_text(lua, encoding="utf-8")
    return lua_path


def launch_playtest(
    pid: str,
    mode: str = "training",
    char_title: str = "",
    base_rom_path: str | None = None,
    opponent_mod_id: str | None = None,
) -> dict[str, Any]:
    """Launch a live playtest strictly via in-RAM Mod soft-patching on top of the verified Official ROM.
    Optionally mounts a second Character Studio Mod on P2 via `opponent_mod_id`!"""
    rom_info = verify_official_rom(base_rom_path)
    clean_pid = sanitize_project_id(pid)
    stage_dir = Path(tempfile.gettempdir()) / f"yyh_studio_play_{clean_pid}"
    stage_dir.mkdir(parents=True, exist_ok=True)
    # Remove any legacy modified `.md` ROM file in stage_dir if present from old versions
    for stale_md in stage_dir.glob("*.md"):
        try:
            stale_md.unlink()
        except OSError:
            pass

    if mode == "vs_ai":
        play_script = REPO_DIR / "scripts" / "play_vs_ai.py"
        if not play_script.exists():
            raise FileNotFoundError(f"未找到 AI 对战脚本: {play_script}")
        inst = install_project_as_char_mod(pid, activate_in_launcher=True)
        cmd = [
            _interactive_python_exe(),
            str(play_script),
            "--nogui",
            "--hd",
            "--rom",
            str(rom_info["path"]),
            "--mode",
            "1v1",
            "--preset",
            "v22_pro",
            "--p1-char",
            f"mod:{pid}",
        ]
        if opponent_mod_id:
            install_project_as_char_mod(opponent_mod_id, activate_in_launcher=True)
            cmd.extend(["--p2-char", f"mod:{opponent_mod_id}"])
        proc = subprocess.Popen(
            cmd,
            cwd=str(REPO_DIR),
            **_visible_win32_popen_kwargs(),
        )
        return {
            "ok": True,
            "mode": "vs_ai",
            "pid": proc.pid,
            "mod_path": str(inst["path"]),
            "opponent_mod_id": opponent_mod_id,
            "rom_crc32": rom_info["crc32"],
        }

    patch_path = stage_dir / f"{clean_pid}.yyhpatch"
    proj_data = load_project_json(pid)
    p2_rom_idx: int | None = None
    p2_label = ""
    if opponent_mod_id:
        opp_data = load_project_json(opponent_mod_id)
        p1_is_van = proj_data.get("project_kind") == "vanilla_mod" and proj_data.get("vanilla_slot") is not None
        p2_is_van = opp_data.get("project_kind") == "vanilla_mod" and opp_data.get("vanilla_slot") is not None
        p1_slot = int(proj_data["vanilla_slot"]) if p1_is_van else 3
        p2_slot = int(opp_data["vanilla_slot"]) if p2_is_van else (1 if p1_slot == 3 else 3)
        if p2_slot == p1_slot:
            raise ValueError(f"P1 ({pid}) 与对手 Mod ({opponent_mod_id}) 占用了相同槽位 slot={p1_slot}")
        pkg1 = stage_dir / f"{clean_pid}.yyhchar"
        pkg2 = stage_dir / f"{sanitize_project_id(opponent_mod_id)}.yyhchar"
        pkg1.write_bytes(export_yyhchar_bytes(pid))
        pkg2.write_bytes(export_yyhchar_bytes(opponent_mod_id))
        _, rep = build_multi_mod_runtime_patch(
            [(p1_slot, pkg1), (p2_slot, pkg2)],
            out_patch_path=patch_path,
            base_rom_path=rom_info["path"],
        )
        p2_rom_idx = ROM_FIGHTER_SLOTS[p2_slot]["rom_idx"]
        p2_label = f"{opp_data.get('profile', {}).get('name', opponent_mod_id)} [Mod]"
        if mode == "training" and rep.get("expanded_4mb"):
            # Auto-upgrade to HD-2D Client when dual-mod needs 4MB ROM expansion (BizHawk MD CART is 3MB!)
            mode = "hd_client"
    else:
        _, rep = build_runtime_mod_patch_from_project(pid, out_patch_path=patch_path, base_rom_path=rom_info["path"])

    # Unified native yyh_hd engine (Windows & macOS — zero BizHawk required!):
    # `training` launches 1994 Raw Pixel mode with live hitboxes (--render-mode 2 --debug-hitboxes);
    # `hd_client` launches full L3/L4 HD-2D mode. Local dev can still request `bizhawk_training` explicitly.
    use_hd_training = (mode == "training")
    if mode in ("hd_client", "training"):
        if not HD_DLL.exists():
            raise FileNotFoundError(f"未找到原生游戏引擎库: {HD_DLL}")
        p1_slot = int(rep.get("target_slot", 3))
        p1_rom_idx_hd = ROM_FIGHTER_SLOTS[p1_slot]["rom_idx"]
        p2_rom_idx_hd = p2_rom_idx if p2_rom_idx is not None else (11 if p1_rom_idx_hd != 11 else 4)
        mod_id_args = [f"{p1_rom_idx_hd}={pid}"]
        if opponent_mod_id and p2_rom_idx is not None:
            mod_id_args.append(f"{p2_rom_idx}={opponent_mod_id}")
        hd_packs_arg = _resolve_enabled_hd_packs_arg()

        cli_args = [
            "yyh_hd",
            "--rom", str(rom_info["path"]),
            "--mod-patch", str(patch_path),
            "--quick-battle", f"{p1_rom_idx_hd},{p2_rom_idx_hd},6",
        ]
        for mid_a in mod_id_args:
            cli_args.extend(["--mod-id", mid_a])
        if hd_packs_arg and not use_hd_training:
            cli_args.extend(["--hd-packs", hd_packs_arg])
        if use_hd_training:
            cli_args.extend(["--render-mode", "2", "--debug-hitboxes"])

        helper_code = _make_hd_dll_runner_code(cli_args)
        proc = subprocess.Popen(
            [_interactive_python_exe(), "-c", helper_code],
            cwd=str(REPO_DIR),
            **_visible_win32_popen_kwargs(),
        )
        return {
            "ok": True,
            "mode": "hd_training" if use_hd_training else "hd_client",
            "pid": proc.pid,
            "opponent_mod_id": opponent_mod_id,
            "rom_crc32": rom_info["crc32"],
            "patch_bytes": rep["patch_bytes"],
        }

    # Local dev BizHawk Training Sandbox (unmodified official ROM + Lua in-RAM MD CART soft-patch!)
    if not _has_bizhawk_sandbox():
        raise FileNotFoundError(f"未找到 BizHawk 模拟器或练功房存档: {EMU_EXE} / {BUILD_STATE}")
    official_ascii_rom = _stage_unmodified_official_rom_ascii(rom_info)
    stage_state = stage_dir / "build_2p.state"
    shutil.copy2(BUILD_STATE, stage_state)
    cfg = _build_training_config(stage_dir, sound_on=True)
    proj_skills = proj_data.get("skills")
    p1_slot = int(rep.get("target_slot", 3))
    p1_rom_idx = ROM_FIGHTER_SLOTS[p1_slot]["rom_idx"]
    lua = _write_studio_training_lua(
        stage_dir, stage_state, patch_path, char_title or pid,
        smoke_frames=0, skills=proj_skills, p1_rom_idx=p1_rom_idx,
        p2_rom_idx=p2_rom_idx, p2_label=p2_label,
    )
    proc = subprocess.Popen(
        [str(EMU_EXE), f"--config={cfg}", f"--lua={lua}", str(official_ascii_rom)],
        cwd=str(REPO_DIR),
        **_visible_win32_popen_kwargs(),
    )
    return {
        "ok": True,
        "mode": "training",
        "pid": proc.pid,
        "opponent_mod_id": opponent_mod_id,
        "rom_crc32": rom_info["crc32"],
        "patch_bytes": rep["patch_bytes"],
    }


def _run_hd_dll_headless_smoke(
    pid: str,
    frames: int,
    rom_info: dict[str, Any],
    stage_dir: Path,
    patch_path: Path,
    rep: dict[str, Any],
) -> dict[str, Any]:
    """Native headless OpenGL 3.3 (`yyh_hd.dll`) smoke test — zero BizHawk or external states required!"""
    if not HD_DLL.is_file():
        raise FileNotFoundError(f"未找到高清引擎 DLL: {HD_DLL}")
    p1_slot = int(rep.get("target_slot", 3))
    p1_rom_idx = ROM_FIGHTER_SLOTS[p1_slot]["rom_idx"]
    p2_rom_idx = 11 if p1_rom_idx != 11 else 4
    total_f = max(60, int(frames)) + 290  # include ~285f native intro before live input frames

    # Build simple 2-port input sequence: idle through intro, then walk forward + light/heavy + projectile motion
    buf = bytearray()
    for f in range(total_f):
        p1 = 0
        if f >= 290:
            rel = f - 290
            if rel < 16:
                p1 = 1 << 7  # RIGHT
            elif rel < 24:
                p1 = 1 << 1  # A
            elif rel < 36:
                p1 = 1 << 5  # DOWN
            elif rel < 44:
                p1 = (1 << 5) | (1 << 7)  # DOWN+RIGHT
            elif rel < 54:
                p1 = (1 << 7) | (1 << 0)  # RIGHT+B
            elif rel % 18 < 6:
                p1 = 1 << 8  # C
        buf.extend(struct.pack("<HH", p1, 0))

    rep_bin = stage_dir / "smoke_inputs.bin"
    rep_bin.write_bytes(bytes(buf))
    ver_json = stage_dir / "smoke_verify.json"
    st_dir = REPO_DIR / "hd_client" / "states"
    st_dir.mkdir(parents=True, exist_ok=True)
    cfg_p = stage_dir / "smoke_hd.cfg"
    cfg_lines = [
        f"rom={rom_info['path']}",
        f"state_dir={st_dir.resolve()}",
        "mode=1v1",
        "replay_mode=1",
        "rec_ports=2",
        f"replay_file={rep_bin.resolve()}",
        f"replay_verify_out={ver_json.resolve()}",
        f"mod_patch={patch_path.resolve()}",
        "ai_p1=0",
        "ai_p2=0",
        "sound_on=0",
        "chromeless=1",
        "zoom=3",
        f"s0={p1_rom_idx}",
        "s1=0",
        "s2=0",
        f"s3={p2_rom_idx}",
        "stage=6",
    ]
    cfg_p.write_text("\n".join(cfg_lines) + "\n", encoding="utf-8")

    helper = _make_hd_dll_runner_code(["yyh_hd", "--ai-cfg", str(cfg_p)])
    proc = subprocess.run(
        [sys.executable, "-c", helper],
        cwd=str(REPO_DIR),
        capture_output=True,
        text=True,
        timeout=75,
        check=False,
    )
    if proc.returncode != 0 or not ver_json.is_file():
        return {
            "ok": False,
            "engine": "yyh_hd.dll",
            "error": f"HD 内存冒烟测试失败 (rc={proc.returncode}): {(proc.stderr or proc.stdout)[-400:]}",
        }
    vdata = json.loads(ver_json.read_text(encoding="utf-8"))
    fighters = vdata.get("fighters") or []
    return {
        "ok": len(fighters) >= 2,
        "engine": "yyh_hd.dll",
        "frames": int(vdata.get("total_frames", total_f)),
        "fighters_active": len(fighters),
        "crashed": False,
        "patch_bytes": rep.get("patch_bytes", 0),
        "rom_crc32": rom_info["crc32"],
        "zero_rom_modified_on_disk": True,
    }


def run_headless_smoke_test(pid: str, frames: int = 95, base_rom_path: str | None = None) -> dict[str, Any]:
    """Run automated headless verification strictly via UNMODIFIED Official ROM + in-RAM `.yyhpatch`!"""
    rom_info = verify_official_rom(base_rom_path)
    clean_pid = sanitize_project_id(pid)
    stage_dir = Path(tempfile.gettempdir()) / f"yyh_studio_smoke_{clean_pid}"
    if stage_dir.exists():
        shutil.rmtree(stage_dir, ignore_errors=True)
    stage_dir.mkdir(parents=True, exist_ok=True)
    patch_path = stage_dir / f"{clean_pid}.yyhpatch"
    _, rep = build_runtime_mod_patch_from_project(pid, out_patch_path=patch_path, base_rom_path=rom_info["path"])
    if HD_DLL.is_file() or not _has_bizhawk_sandbox():
        return _run_hd_dll_headless_smoke(pid, frames, rom_info, stage_dir, patch_path, rep)
    official_ascii_rom = _stage_unmodified_official_rom_ascii(rom_info)
    stage_state = stage_dir / "build_2p.state"
    shutil.copy2(BUILD_STATE, stage_state)
    cfg = _build_training_config(stage_dir, sound_on=False)
    proj_data = load_project_json(pid)
    proj_skills = normalize_skills_commands(proj_data.get("skills"))
    p1_slot = int(rep.get("target_slot", 3))
    p1_rom_idx = ROM_FIGHTER_SLOTS[p1_slot]["rom_idx"]
    # Choose smoke skill index: slot 2 if enabled, else first enabled custom skill, else 0 (native 236+B)
    smoke_sk = 0
    if proj_data.get("project_kind") != "vanilla_mod" or proj_data.get("vanilla_skill_mode") != "vanilla":
        if proj_skills.get("ground_projectile", {}).get("enabled", True):
            smoke_sk = 2
        else:
            for idx_s, k_s in enumerate(SKILL_ORDER, start=1):
                if proj_skills.get(k_s, {}).get("enabled", True):
                    smoke_sk = idx_s
                    break
    lua = _write_studio_training_lua(
        stage_dir, stage_state, patch_path, pid,
        smoke_frames=frames, skills=proj_skills, p1_rom_idx=p1_rom_idx, smoke_skill_idx=smoke_sk,
    )
    subprocess.run(
        [str(EMU_EXE), f"--config={cfg}", f"--lua={lua}", "--chromeless", str(official_ascii_rom)],
        cwd=str(REPO_DIR),
        timeout=75,
        check=False,
    )
    res_file = stage_dir / "smoke_result.json"
    if not res_file.exists():
        return {"ok": False, "error": "Smoke test did not produce output"}
    out = json.loads(res_file.read_text(encoding="utf-8"))
    out["rom_crc32"] = rom_info["crc32"]
    out["zero_rom_modified_on_disk"] = True
    return out
