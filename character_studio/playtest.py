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
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from .mod_patcher import (
    build_runtime_mod_patch_from_project,
    verify_official_rom,
)
from .project_io import REPO_DIR, export_yyhchar_bytes

EMU_EXE = REPO_DIR / "emulator" / "EmuHawk.exe"
BASE_CFG = REPO_DIR / "emulator" / "yyh_play_config.ini"
BUILD_STATE = REPO_DIR / "states" / "live" / "build_2p.state"
HD_DLL = REPO_DIR / "hd_client" / "bin" / "yyh_hd.dll"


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


def _write_studio_training_lua(
    stage_dir: Path,
    state_path: Path,
    patch_path: Path,
    char_title: str,
    smoke_frames: int = 0,
) -> Path:
    lua_path = stage_dir / "studio_training.lua"
    state_lua = str(state_path).replace("\\", "/")
    patch_lua = str(patch_path).replace("\\", "/")
    smoke_log = str(stage_dir / "smoke_result.json").replace("\\", "/")
    safe_title = char_title.replace('"', "'").replace("\\", "")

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
  {3, "Hiei"},
  {8, "Sensui"},
  {1, "Kuwabara"},
  {5, "Genkai"},
  {9, "Toguro"},
}
local opp_idx = 1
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
  local p1_slot = 4
  memory.write_u8(0xFFA100, p1_slot); memory.write_u8(0xFFA103, p2_slot)
  memory.write_u8(0xFFA10C, 1);       memory.write_u8(0xFFA10F, p1_slot)
  memory.write_u8(0xFFA110, p1_slot); memory.write_u8(0xFFA111, p2_slot)
  memory.write_u8(0xFFA140, p1_slot); memory.write_u8(0xFFA141, p2_slot)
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

local function trigger_macro(idx, fl)
  local fk = dir_key(fl, true)
  if idx == 1 then
    local s = {}; for i=1,16 do s[i] = (i%2==1) and {A=true} or {} end
    start_macro("[1] Rush Combo (Mash A)", s)
  elseif idx == 2 then
    start_macro("[2] Projectile (236+B)", {{Down=true},{Down=true},{Down=true,[fk]=true},{Down=true,[fk]=true},{[fk]=true,B=true},{[fk]=true,B=true}})
  elseif idx == 3 then
    start_macro("[3] Air Barrage (Air 236+B)", {{Up=true,[fk]=true},{Up=true},{Up=true},{},{},{},{},{},{Down=true},{Down=true},{Down=true,[fk]=true},{[fk]=true,B=true},{[fk]=true,B=true}})
  elseif idx == 4 then
    start_macro("[4] Sky Strike (22+B)", {{Down=true},{Down=true},{},{},{Down=true,B=true},{Down=true,B=true}})
  elseif idx == 5 then
    start_macro("[5] Blink Clones (236+A)", {{Down=true},{Down=true},{Down=true,[fk]=true},{Down=true,[fk]=true},{[fk]=true,A=true},{[fk]=true,A=true}})
  elseif idx == 6 then
    start_macro("[6] Fusion Heal (22+A)", {{Down=true},{Down=true},{},{},{Down=true,A=true},{Down=true,A=true}})
  elseif idx == 7 then
    memory.write_u16_be(0xFF8478, 80); memory.write_u16_be(0xFF847A, 80); memory.write_u16_be(0xFF84B8, 223)
    start_macro("[7] Ultimate Super (626+A)", {{[fk]=true},{[fk]=true},{Down=true},{Down=true},{[fk]=true,A=true},{[fk]=true,A=true}})
  end
end

-- Live Hardware Hitbox/Hurtbox/Pushbox Renderer directly from M68K ROM Tables!
local function draw_box(cam_x, fx, fy, fl, b0, b1, b2, b3, col_line, col_fill)
  local hw = b0 & 0x7F
  local cx = b1 - 0x80
  if fl then cx = -cx end
  local hh = b2
  local cy = b3 - 0x90
  local sx = (fx - cam_x) + cx
  local sy = (fy - 16) + cy
  local x0, y0, x1, y1 = sx - hw, sy - hh, sx + hw, sy + hh
  if x1 >= 0 and x0 < 320 and y1 >= 0 and y0 < 224 then
    gui.drawBox(x0, y0, x1, y1, col_line, col_fill)
  end
end

local function draw_fighter_boxes(base, cam_x)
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
  if flg == 0 or off >= 0x2000 then return end

  local fx = memory.read_s16_be(base + 0x40)
  local fy = memory.read_s16_be(base + 0x44)
  local fl = (memory.read_u8(base + 0x61) & 1) ~= 0
  local p = htbl + off

  local function read_list(col_l, col_f)
    for _ = 1, 6 do
      local b0 = memory.read_u8(p); local b1 = memory.read_u8(p+1)
      local b2 = memory.read_u8(p+2); local b3 = memory.read_u8(p+3)
      p = p + 4
      draw_box(cam_x, fx, fy, fl, b0, b1, b2, b3, col_l, col_f)
      if (b0 & 0x80) ~= 0 then break end
    end
  end

  if (flg & 0x40) ~= 0 then
    p = p + 4
    read_list(0xFFFF3344, 0x55FF2233)
  end
  if (flg & 0x20) ~= 0 then
    read_list(0xAAFFDD33, 0x20FFDD33)
  end
  if (flg & 0x10) ~= 0 then
    read_list(0xDD33AAFF, 0x302288FF)
  end
  if (flg & 0x08) ~= 0 then
    local b0 = memory.read_u8(p); local b1 = memory.read_u8(p+1)
    local b2 = memory.read_u8(p+2); local b3 = memory.read_u8(p+3)
    draw_box(cam_x, fx, fy, fl, b0, b1, b2, b3, 0xCC33EE88, 0x2022DD77)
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
      trigger_macro(2, false)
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
    local cam_x = memory.read_s16_be(0xFFA012) - 320
    draw_fighter_boxes(0xFF8400, cam_x)
    draw_fighter_boxes(0xFF9000, cam_x)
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
    )
    lua_path.write_text(lua, encoding="utf-8")
    return lua_path


def launch_playtest(
    pid: str,
    mode: str = "training",
    char_title: str = "",
    base_rom_path: str | None = None,
) -> dict[str, Any]:
    """Launch a live playtest strictly via in-RAM Mod soft-patching on top of the verified Official ROM."""
    rom_info = verify_official_rom(base_rom_path)
    stage_dir = Path(tempfile.gettempdir()) / f"yyh_studio_play_{pid}"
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
        staged_mod = stage_dir / f"{pid}.yyhchar"
        staged_mod.write_bytes(export_yyhchar_bytes(pid))
        proc = subprocess.Popen(
            [sys.executable, str(play_script), "--char-mod", str(staged_mod)],
            cwd=str(REPO_DIR),
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        )
        return {"ok": True, "mode": "vs_ai", "pid": proc.pid, "mod_path": str(staged_mod), "rom_crc32": rom_info["crc32"]}

    patch_path = stage_dir / f"{pid}.yyhpatch"
    _, rep = build_runtime_mod_patch_from_project(pid, out_patch_path=patch_path, base_rom_path=rom_info["path"])

    if mode == "hd_client":
        if not HD_DLL.exists():
            raise FileNotFoundError(f"未找到 L3 高清引擎 DLL: {HD_DLL}")
        helper_code = (
            "import ctypes, sys; "
            f"lib = ctypes.CDLL(r'{HD_DLL}'); "
            "lib.yyh_hd_run_cli.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_char_p)]; "
            "lib.yyh_hd_run_cli.restype = ctypes.c_int; "
            f"args = [b'yyh_hd', b'--rom', r'{rom_info['path']}'.encode('utf-8'), "
            f"b'--mod-patch', r'{patch_path}'.encode('utf-8')]; "
            "arr = (ctypes.c_char_p * len(args))(*args); "
            "sys.exit(lib.yyh_hd_run_cli(len(args), arr))"
        )
        proc = subprocess.Popen(
            [sys.executable, "-c", helper_code],
            cwd=str(REPO_DIR),
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        )
        return {
            "ok": True,
            "mode": "hd_client",
            "pid": proc.pid,
            "rom_crc32": rom_info["crc32"],
            "patch_bytes": rep["patch_bytes"],
        }

    # Default: BizHawk Training Sandbox (unmodified official ROM + Lua in-RAM MD CART soft-patch!)
    if not EMU_EXE.exists():
        raise FileNotFoundError(f"未找到 BizHawk 模拟器: {EMU_EXE}")
    official_ascii_rom = _stage_unmodified_official_rom_ascii(rom_info)
    stage_state = stage_dir / "build_2p.state"
    shutil.copy2(BUILD_STATE, stage_state)
    cfg = _build_training_config(stage_dir, sound_on=True)
    lua = _write_studio_training_lua(stage_dir, stage_state, patch_path, char_title or pid, smoke_frames=0)
    proc = subprocess.Popen(
        [str(EMU_EXE), f"--config={cfg}", f"--lua={lua}", str(official_ascii_rom)],
        cwd=str(REPO_DIR),
        creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    )
    return {
        "ok": True,
        "mode": "training",
        "pid": proc.pid,
        "rom_crc32": rom_info["crc32"],
        "patch_bytes": rep["patch_bytes"],
    }


def run_headless_smoke_test(pid: str, frames: int = 95, base_rom_path: str | None = None) -> dict[str, Any]:
    """Run automated headless BizHawk verification strictly via UNMODIFIED Official ROM + in-RAM `.yyhpatch`!"""
    rom_info = verify_official_rom(base_rom_path)
    stage_dir = Path(tempfile.gettempdir()) / f"yyh_studio_smoke_{pid}"
    if stage_dir.exists():
        shutil.rmtree(stage_dir, ignore_errors=True)
    stage_dir.mkdir(parents=True, exist_ok=True)
    patch_path = stage_dir / f"{pid}.yyhpatch"
    build_runtime_mod_patch_from_project(pid, out_patch_path=patch_path, base_rom_path=rom_info["path"])
    official_ascii_rom = _stage_unmodified_official_rom_ascii(rom_info)
    stage_state = stage_dir / "build_2p.state"
    shutil.copy2(BUILD_STATE, stage_state)
    cfg = _build_training_config(stage_dir, sound_on=False)
    lua = _write_studio_training_lua(stage_dir, stage_state, patch_path, pid, smoke_frames=frames)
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
