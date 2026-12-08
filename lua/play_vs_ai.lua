-- Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
-- Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
-- See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
-- third-party platform/lobby integration, and rebranded redistribution are prohibited.
-- Real-time 60fps BizHawk Lua bridge for live Human vs AI / 2v2 Co-op / 1v3 Takeover / AI vs AI.
-- 100% DIRECT M68K RAM MATCH CONSTRUCTION (ZERO simulated menu/cursor button presses!).
-- Loads a post-Stage-Select builder savestate, writes exact fighters/teams/stage directly to M68K RAM
-- (0xFFA100..03, 0xFFA10C..0F, 0xFFA110..13, 0xFFA140..43, 0xFFA061), and jumps straight into battle
-- at strict 60fps with full Sega MD audio.
-- Protocol: BizHawk native framing ("<byte-length> <json>") in both directions.

local script_dir = debug.getinfo(1, "S").source:match("@(.*[\\/])") or ""
local temp_dir = (os.getenv("TEMP") or "C:/Temp"):gsub("\\", "/")
local cfg_temp_path = temp_dir .. "/yyh_play_vs_ai_cfg.lua"
local cfg = nil
local ok_t, res_t = pcall(dofile, cfg_temp_path)
if ok_t and type(res_t) == "table" then
  cfg = res_t
else
  cfg = dofile(script_dir .. "play_vs_ai_cfg.lua")
end

local SLOT_BASES = { 0xFF8400, 0xFF8800, 0xFF8C00, 0xFF9000 }
local OBJ_OFFSETS = { 0x100, 0x200, 0x300 }

local CHAR_SHORT = {
  [1] = "Genkai", [2] = "Kurama", [3] = "Kuwabara", [4] = "Yusuke",
  [5] = "Hiei",   [6] = "Sensui", [7] = "Jin",      [8] = "Itsuki",
  [9] = "EToguro",[10] = "Chu",   [11] = "Toguro",
}

local EMPTY_PAD = {
  Up = false, Down = false, Left = false, Right = false,
  A = false, B = false, C = false,
  X = false, Y = false, Z = false,
  Start = false, Mode = false,
}

-- Crisp 3x5 arcade bitmap pixel font for native 320x224 Genesis HUD version badge replacement
local MINI_FONT = {
  ["V"] = { "000", "101", "101", "101", "010" },
  ["A"] = { "010", "101", "111", "101", "101" },
  ["I"] = { "111", "010", "010", "010", "111" },
  ["P"] = { "110", "101", "110", "100", "100" },
  ["C"] = { "011", "100", "100", "100", "011" },
  ["S"] = { "011", "100", "010", "001", "110" },
  ["B"] = { "110", "101", "110", "101", "110" },
  ["0"] = { "111", "101", "101", "101", "111" },
  ["1"] = { "010", "110", "010", "010", "111" },
  ["2"] = { "111", "001", "111", "100", "111" },
  ["3"] = { "111", "001", "111", "001", "111" },
  ["4"] = { "101", "101", "111", "001", "001" },
  ["5"] = { "111", "100", "111", "001", "111" },
  ["6"] = { "111", "100", "111", "101", "111" },
  ["7"] = { "111", "001", "001", "010", "010" },
  ["8"] = { "111", "101", "111", "101", "111" },
  ["9"] = { "111", "101", "111", "001", "111" },
  ["."] = { "0", "0", "0", "0", "1" },
}

local function draw_hud_badge(bx, by, label, text_col, border_col)
  label = string.upper(tostring(label or "AI"))
  local tw = 0
  local glyphs = {}
  for i = 1, #label do
    local ch = label:sub(i, i)
    local g = MINI_FONT[ch]
    if g then
      local gw = #g[1]
      glyphs[#glyphs + 1] = { g = g, w = gw }
      tw = tw + gw + (i < #label and 1 or 0)
    end
  end
  if #glyphs == 0 then return end

  local box_w = math.max(16, tw + 4)
  gui.drawBox(bx, by, bx + box_w - 1, by + 8, border_col, 0xEE0D1526)

  local cx = bx + math.floor((box_w - tw) / 2)
  local cy = by + 2
  for _, item in ipairs(glyphs) do
    local g = item.g
    for r = 1, 5 do
      local row = g[r]
      for c = 1, item.w do
        if row:sub(c, c) == "1" then
          gui.drawPixel(cx + c, cy + r, 0xFF000000)
          gui.drawPixel(cx + c - 1, cy + r - 1, text_col)
        end
      end
    end
    cx = cx + item.w + 1
  end
end

local function draw_ai_hud_badges(n_fighters, is_ai_p1, is_ai_p2, badge_text)
  if not badge_text or badge_text == "" then return end
  local gold_txt = 0xFFFFE048
  local gold_brd = 0xFFD99B1E
  local cyan_txt = 0xFF56F4FF
  local cyan_brd = 0xFF2898C8

  if n_fighters == 2 then
    if is_ai_p1 then draw_hud_badge(71, 32, badge_text, cyan_txt, cyan_brd) end
    if is_ai_p2 then draw_hud_badge(215, 32, badge_text, gold_txt, gold_brd) end
  elseif n_fighters == 4 then
    if is_ai_p1 then draw_hud_badge(15, 32, badge_text, gold_txt, gold_brd) end
    if is_ai_p2 then draw_hud_badge(231, 32, badge_text, cyan_txt, cyan_brd) end
  end
end

local function bit_on(mask, bitval)
  return (math.floor(mask / bitval) % 2) == 1
end

-- Exact yyh/native.py BUTTONS bitmask -> BizHawk 6-button Genesis pad table.
local function mask_to_pad(mask)
  mask = mask or 0
  return {
    B = bit_on(mask, 1),
    A = bit_on(mask, 2),
    Mode = bit_on(mask, 4),
    Start = bit_on(mask, 8),
    Up = bit_on(mask, 16),
    Down = bit_on(mask, 32),
    Left = bit_on(mask, 64),
    Right = bit_on(mask, 128),
    C = bit_on(mask, 256),
    Y = bit_on(mask, 512),
    X = bit_on(mask, 1024),
    Z = bit_on(mask, 2048),
  }
end

-- Exact inverse: BizHawk 6-button Genesis pad table -> 12-bit integer mask.
local function pad_to_mask(pad)
  if not pad then return 0 end
  local m = 0
  if pad["B"] then m = m + 1 end
  if pad["A"] then m = m + 2 end
  if pad["Mode"] then m = m + 4 end
  if pad["Start"] then m = m + 8 end
  if pad["Up"] then m = m + 16 end
  if pad["Down"] then m = m + 32 end
  if pad["Left"] then m = m + 64 end
  if pad["Right"] then m = m + 128 end
  if pad["C"] then m = m + 256 end
  if pad["Y"] then m = m + 512 end
  if pad["X"] then m = m + 1024 end
  if pad["Z"] then m = m + 2048 end
  return m
end

local function file_exists(path)
  if not path or path == "" then return false end
  local f = io.open(path, "rb")
  if f then f:close(); return true end
  return false
end

local function pick_distinct_char(used)
  local pool = {}
  for i = 1, 11 do
    if not used[i] then pool[#pool + 1] = i end
  end
  if #pool == 0 then
    return math.random(1, 11)
  end
  local chosen = pool[math.random(1, #pool)]
  used[chosen] = true
  return chosen
end

local function resolve_char(spec, used, force_random)
  if (not force_random) and spec and spec >= 1 and spec <= 11 then
    used[spec] = true
    return spec
  end
  return pick_distinct_char(used)
end

local function resolve_stage(spec, force_random)
  if (not force_random) and spec and spec >= 0 and spec <= 14 and (spec % 2 == 0) then
    return spec
  end
  return math.random(0, 7) * 2
end

local headless_test = (cfg.test_frames or 0) > 0

-- UNCONDITIONALLY enforce 60fps & audio after direct RAM match construction
local function enforce_realtime_av()
  if headless_test then
    emu.limitframerate(false)
    client.SetSoundOn(false)
  else
    emu.limitframerate(true)
    client.SetSoundOn(cfg.sound_on ~= false)
  end
end

-- Pure in-RAM .yyhpatch Character Mod soft-patcher (ZERO modified ROM file ever written to disk!)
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

local build_state_path = cfg.build_state or ""
local mode = cfg.mode or "1v1"

-- Highest-contrast official Treasure shared 4P palette (4..11 @ 0x283CC0) per character 1..11
local BEST_P4_PAL = { 11, 6, 9, 7, 4, 8, 5, 11, 9, 7, 5 }

-- Assign distinct palette indices to duplicate characters across all 4 fighter slots.
-- Visits hardware CRAM slots (1=Slot0/Pal1, 2=Slot1/Pal2, 4=Slot3/Pal3) before 3=Slot2
-- so every duplicate fighter gets its own distinct authentic palette!
local function assign_distinct_palettes(chars)
  local pals = { 0, 0, 0, 0 }
  local counts = {}
  local has_mod = (cfg.mod_patch and cfg.mod_patch ~= "")
  for _, idx in ipairs({ 1, 2, 4, 3 }) do
    local c = chars[idx] or 0
    if c >= 1 and c <= 11 then
      local occ = counts[c] or 0
      counts[c] = occ + 1
      if occ < 3 then
        pals[idx] = occ
      elseif has_mod and c == 4 then
        pals[idx] = 3
      else
        pals[idx] = BEST_P4_PAL[c] or 4
      end
    end
  end
  return pals
end

-- Direct M68K RAM match constructor: ZERO simulated menu clicks, ZERO cursor inputs!
local function direct_build_match(force_random_foes)
  if not file_exists(build_state_path) then
    return false, "Missing builder savestate"
  end

  gui.clearGraphics()
  emu.limitframerate(false)
  client.SetSoundOn(false)
  savestate.load(build_state_path)
  if cfg.mod_patch and cfg.mod_patch ~= "" then
    apply_yyhpatch_in_ram(cfg.mod_patch)
  end

  local used = {}
  -- Seed used table with any fixed (non-random) picks first so random slots don't collide with them
  if not force_random_foes then
    for _, k in ipairs({ "s0", "s1", "s2", "s3" }) do
      local v = cfg[k]
      if v and v >= 1 and v <= 11 then used[v] = true end
    end
  end

  local rand_p1 = force_random_foes and (mode == "ai_vs_ai")
  local i0, i1, i2, i3 = 0, 0, 0, 0
  local st = resolve_stage(cfg.stage, force_random_foes)
  local rom_diff = cfg.rom_diff
  if rom_diff ~= 0 and rom_diff ~= 2 and rom_diff ~= 4 and rom_diff ~= 6 then
    rom_diff = 6
  end

  if cfg.flexible_roster == true then
    local is_2p = (mode == "1v1" or mode == "ai_vs_ai")
    local s_teams = cfg.slot_teams or {}
    local s_ctrls = cfg.slot_ctrls or {}
    local s_brains = cfg.slot_brains or {}
    local chars = { 0, 0, 0, 0 }
    local teams = { 0, 0, 0, 0 }
    local ctrls = { 0, 0, 0, 0 }
    if is_2p then
      local r0 = force_random_foes and (s_brains[1] ~= "human")
      local r3 = force_random_foes and (s_brains[4] ~= "human")
      i0 = resolve_char(cfg.s0, used, r0)
      i3 = resolve_char(cfg.s3, used, r3)
      chars[1], chars[4] = i0, i3
      teams[1] = (s_teams[1] and s_teams[1] > 0) and s_teams[1] or 1
      teams[4] = (s_teams[4] and s_teams[4] > 0) and s_teams[4] or 4
      ctrls[1] = s_ctrls[1] or 1
      ctrls[4] = s_ctrls[4] or 2
    else
      local specs = { cfg.s0, cfg.s1, cfg.s2, cfg.s3 }
      for idx = 1, 4 do
        local rs = force_random_foes and (s_brains[idx] ~= "human")
        chars[idx] = resolve_char(specs[idx], used, rs)
        if s_teams[idx] and s_teams[idx] > 0 then
          teams[idx] = s_teams[idx]
        elseif mode == "ffa" then
          teams[idx] = idx
        elseif mode == "2v2" then
          teams[idx] = (idx <= 2) and 1 or 2
        else
          teams[idx] = (idx == 1) and 1 or 2
        end
        ctrls[idx] = s_ctrls[idx] or 0
      end
      i0, i1, i2, i3 = chars[1], chars[2], chars[3], chars[4]
    end
    local pals = assign_distinct_palettes(chars)
    local hchars = { 0, 0, 0, 0 }
    local hpals = { 0, 0, 0, 0 }
    for idx = 1, 4 do
      memory.write_u8(0xFFA100 + idx - 1, chars[idx])
      memory.write_u8(0xFFA104 + idx - 1, ctrls[idx])
      memory.write_u8(0xFFA108 + idx - 1, pals[idx])
      memory.write_u8(0xFFA10C + idx - 1, teams[idx])
      if ctrls[idx] >= 1 and ctrls[idx] <= 4 then
        hchars[ctrls[idx]] = chars[idx]
        hpals[ctrls[idx]] = pals[idx]
      end
    end
    for idx = 1, 4 do
      memory.write_u8(0xFFA110 + idx - 1, hchars[idx])
      memory.write_u8(0xFFA114 + idx - 1, hpals[idx])
    end
    if is_2p then
      memory.write_u8(0xFFA140, i0)
      memory.write_u8(0xFFA141, i3)
      memory.write_u8(0xFFA142, 0)
      memory.write_u8(0xFFA143, 0)
      memory.write_u8(0xFFA160, pals[1])
      memory.write_u8(0xFFA161, pals[4])
      memory.write_u8(0xFFA162, 0)
      memory.write_u8(0xFFA163, 0)
    else
      for idx = 1, 4 do
        memory.write_u8(0xFFA140 + idx - 1, chars[idx])
        memory.write_u8(0xFFA160 + idx - 1, pals[idx])
      end
    end
    memory.write_u8(0xFFA061, st)
    memory.write_u8(0xFFFF13, rom_diff)
  elseif mode == "1v1" or mode == "ai_vs_ai" then
    i0 = resolve_char(cfg.s0, used, rand_p1)
    i3 = resolve_char(cfg.s3, used, force_random_foes)
    local pals = assign_distinct_palettes({ i0, 0, 0, i3 })
    -- Direct write to ROM match-builder struct (2P native mode)
    memory.write_u8(0xFFA100, i0)
    memory.write_u8(0xFFA101, 0)
    memory.write_u8(0xFFA102, 0)
    memory.write_u8(0xFFA103, i3)
    memory.write_u8(0xFFA108, pals[1])
    memory.write_u8(0xFFA109, 0)
    memory.write_u8(0xFFA10A, 0)
    memory.write_u8(0xFFA10B, pals[4])
    memory.write_u8(0xFFA10C, 1)
    memory.write_u8(0xFFA10D, 0)
    memory.write_u8(0xFFA10E, 0)
    memory.write_u8(0xFFA10F, 4)
    memory.write_u8(0xFFA110, i0)
    memory.write_u8(0xFFA111, i3)
    memory.write_u8(0xFFA112, 0)
    memory.write_u8(0xFFA113, 0)
    memory.write_u8(0xFFA114, pals[1])
    memory.write_u8(0xFFA115, pals[4])
    memory.write_u8(0xFFA116, 0)
    memory.write_u8(0xFFA117, 0)
    memory.write_u8(0xFFA140, i0)
    memory.write_u8(0xFFA141, i3)
    memory.write_u8(0xFFA142, 0)
    memory.write_u8(0xFFA143, 0)
    memory.write_u8(0xFFA160, pals[1])
    memory.write_u8(0xFFA161, pals[4])
    memory.write_u8(0xFFA162, 0)
    memory.write_u8(0xFFA163, 0)
    memory.write_u8(0xFFA061, st)
  elseif mode == "2v2" then
    i0 = resolve_char(cfg.s0, used, false)
    i3 = resolve_char(cfg.s3, used, force_random_foes)
    i1 = resolve_char(cfg.s1, used, force_random_foes)
    i2 = resolve_char(cfg.s2, used, force_random_foes)
    local pals = assign_distinct_palettes({ i0, i1, i2, i3 })
    -- Direct write to ROM match-builder struct (4P 2v2: 1P+2P Team 1 vs 2 CP Team 2)
    memory.write_u8(0xFFA100, i0)
    memory.write_u8(0xFFA101, i1)
    memory.write_u8(0xFFA102, i2)
    memory.write_u8(0xFFA103, i3)
    memory.write_u8(0xFFA108, pals[1])
    memory.write_u8(0xFFA109, pals[2])
    memory.write_u8(0xFFA10A, pals[3])
    memory.write_u8(0xFFA10B, pals[4])
    memory.write_u8(0xFFA10C, 1)
    memory.write_u8(0xFFA10D, 2)
    memory.write_u8(0xFFA10E, 2)
    memory.write_u8(0xFFA10F, 1)
    memory.write_u8(0xFFA110, i0)
    memory.write_u8(0xFFA111, i3)
    memory.write_u8(0xFFA112, 0)
    memory.write_u8(0xFFA113, 0)
    memory.write_u8(0xFFA114, pals[1])
    memory.write_u8(0xFFA115, pals[4])
    memory.write_u8(0xFFA116, 0)
    memory.write_u8(0xFFA117, 0)
    memory.write_u8(0xFFA140, i0)
    memory.write_u8(0xFFA141, i3)
    memory.write_u8(0xFFA142, i1)
    memory.write_u8(0xFFA143, i2)
    memory.write_u8(0xFFA160, pals[1])
    memory.write_u8(0xFFA161, pals[4])
    memory.write_u8(0xFFA162, pals[2])
    memory.write_u8(0xFFA163, pals[3])
    memory.write_u8(0xFFA061, st)
  else
    -- 1v3: 1P (Team 1) vs 3 SUPER CP (Team 2)
    i0 = resolve_char(cfg.s0, used, false)
    i1 = resolve_char(cfg.s1, used, force_random_foes)
    i2 = resolve_char(cfg.s2, used, force_random_foes)
    i3 = resolve_char(cfg.s3, used, force_random_foes)
    local pals = assign_distinct_palettes({ i0, i1, i2, i3 })
    memory.write_u8(0xFFA100, i0)
    memory.write_u8(0xFFA101, i1)
    memory.write_u8(0xFFA102, i2)
    memory.write_u8(0xFFA103, i3)
    memory.write_u8(0xFFA108, pals[1])
    memory.write_u8(0xFFA109, pals[2])
    memory.write_u8(0xFFA10A, pals[3])
    memory.write_u8(0xFFA10B, pals[4])
    memory.write_u8(0xFFA10C, 1)
    memory.write_u8(0xFFA10D, 2)
    memory.write_u8(0xFFA10E, 2)
    memory.write_u8(0xFFA10F, 2)
    memory.write_u8(0xFFA110, i0)
    memory.write_u8(0xFFA111, 0)
    memory.write_u8(0xFFA112, 0)
    memory.write_u8(0xFFA113, 0)
    memory.write_u8(0xFFA114, pals[1])
    memory.write_u8(0xFFA115, 0)
    memory.write_u8(0xFFA116, 0)
    memory.write_u8(0xFFA117, 0)
    memory.write_u8(0xFFA140, i0)
    memory.write_u8(0xFFA141, i3)
    memory.write_u8(0xFFA142, i1)
    memory.write_u8(0xFFA143, i2)
    memory.write_u8(0xFFA160, pals[1])
    memory.write_u8(0xFFA161, pals[4])
    memory.write_u8(0xFFA162, pals[2])
    memory.write_u8(0xFFA163, pals[3])
    memory.write_u8(0xFFA061, st)
  end

  -- Silently fast-forward ONLY the ROM's native VRAM/stage loading sequence (~0.25s, zero button presses!)
  for _ = 1, 320 do
    joypad.set(EMPTY_PAD, 1)
    joypad.set(EMPTY_PAD, 2)
    emu.frameadvance()
    if memory.read_u16_be(0xFF8404) == 0x100
      and memory.read_u16_be(0xFF9004) == 0x100
      and memory.read_s16_be(0xFF8478) == 223 then
      break
    end
  end

  enforce_realtime_av()

  local desc
  if mode == "1v1" or mode == "ai_vs_ai" then
    desc = string.format("%s vs %s (Stage %d)", CHAR_SHORT[i0] or "?", CHAR_SHORT[i3] or "?", math.floor(st / 2) + 1)
  elseif mode == "2v2" then
    desc = string.format("%s+%s vs %s+%s (Stage %d)",
      CHAR_SHORT[i0] or "?", CHAR_SHORT[i3] or "?", CHAR_SHORT[i1] or "?", CHAR_SHORT[i2] or "?", math.floor(st / 2) + 1)
  else
    desc = string.format("%s vs %s/%s/%s (Stage %d)",
      CHAR_SHORT[i0] or "?", CHAR_SHORT[i1] or "?", CHAR_SHORT[i2] or "?", CHAR_SHORT[i3] or "?", math.floor(st / 2) + 1)
  end
  return true, desc, (i0 or 0), (i1 or 0), (i2 or 0), (i3 or 0), st
end

local function read_battle_state()
  local fighters = {}
  local objects = {}
  local alive_teams = {}
  local alive_team_count = 0

  for i = 1, 4 do
    local base = SLOT_BASES[i]
    local active_flag = memory.read_u16_be(base + 0x04)
    if active_flag == 0x100 then
      local team = memory.read_u8(base + 0x6F)
      local char_id = memory.read_u16_be(base + 0x20)
      if team > 0 and char_id >= 14 and char_id <= 34 and (char_id % 2 == 0) then
        local hp = memory.read_s16_be(base + 0x78)
        local sp = memory.read_s16_be(base + 0xB8)
        if sp < 0 then sp = 0 end
        local x = memory.read_s16_be(base + 0x08)
        local y = memory.read_s16_be(base + 0x0C)
        local vx = memory.read_s16_be(base + 0x10)
        local vy = memory.read_s16_be(base + 0x14)
        local fac_byte = memory.read_u8(base + 0x61)
        local facing = ((fac_byte % 2) == 0) and 1 or -1
        local pose = memory.read_u8(base + 0x5D)
        local motion = memory.read_u8(base + 0x5F)
        local anim = memory.read_u8(base + 0x6C)
        local anim_idx = memory.read_u8(base + 0x59)
        local anim_delay = memory.read_u8(base + 0x5A)
        local anim_tick = memory.read_u8(base + 0x5B)
        local flags = memory.read_u8(base + 0x5C)
        local lane_off = memory.read_s16_be(base + 0x26)
        local stun_cur = memory.read_s16_be(base + 0x7E)
        local stun_max = memory.read_s16_be(base + 0x80)
        if stun_max < 1 then stun_max = 1 end
        local dizzy_timer = memory.read_u16_be(base + 0x84)
        local hiei_ptr = memory.read_u16_be(base + 0x92)

        if hp >= 0 and not alive_teams[team] then
          alive_teams[team] = true
          alive_team_count = alive_team_count + 1
        end

        fighters[#fighters + 1] = string.format(
          "[%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d]",
          i - 1, char_id, team, hp, sp, x, y, vx, vy, facing,
          pose, motion, anim, anim_idx, anim_delay, anim_tick, flags,
          lane_off, stun_cur, stun_max, dizzy_timer, hiei_ptr
        )

        local olist = {}
        for j = 1, 3 do
          local ob = base + OBJ_OFFSETS[j]
          if memory.read_u16_be(ob + 0x04) == 0x100 then
            local routine = memory.read_u32_be(ob)
            local ox = memory.read_s16_be(ob + 0x08)
            local oy = memory.read_s16_be(ob + 0x0C)
            local ovx = memory.read_s16_be(ob + 0x10)
            local ovy = memory.read_s16_be(ob + 0x14)
            local oloff = memory.read_s16_be(ob + 0x26)
            olist[j] = string.format("[%d,%d,%d,%d,%d,%d]", routine, ox, oy, ovx, ovy, oloff)
          else
            olist[j] = "null"
          end
        end
        objects[#objects + 1] = "[" .. table.concat(olist, ",") .. "]"
      end
    end
  end

  return fighters, objects, #fighters, alive_team_count
end

local function patch_teams_if_needed(cur_mode, n_fighters)
  if n_fighters ~= 4 then return end
  if cfg.flexible_roster == true and type(cfg.slot_teams) == "table" then
    for idx = 1, 4 do
      local tm = cfg.slot_teams[idx]
      if tm and tm > 0 then
        memory.write_u8(SLOT_BASES[idx] + 0x6F, tm)
      end
    end
    return
  end
  if cur_mode == "1v3" then
    memory.write_u8(0xFF846F, 1)
    memory.write_u8(0xFF886F, 2)
    memory.write_u8(0xFF8C6F, 2)
    memory.write_u8(0xFF906F, 2)
  elseif cur_mode == "ffa" then
    memory.write_u8(0xFF846F, 1)
    memory.write_u8(0xFF886F, 2)
    memory.write_u8(0xFF8C6F, 3)
    memory.write_u8(0xFF906F, 4)
  elseif cur_mode == "2v2" then
    memory.write_u8(0xFF846F, 1)
    memory.write_u8(0xFF906F, 1)
    memory.write_u8(0xFF886F, 2)
    memory.write_u8(0xFF8C6F, 2)
  end
end

local function parse_int_array(msg, key)
  local body = msg:match('"' .. key .. '"%s*:%s*%[([^%]]*)%]')
  if not body or body == "" then return nil end
  local arr = {}
  for num in body:gmatch("%-?%d+") do
    arr[#arr + 1] = tonumber(num)
  end
  return arr
end

local function parse_string_field(msg, key)
  return msg:match('"' .. key .. '"%s*:%s*"([^"]*)"')
end

local function send_recv(payload)
  comm.socketServerSend(payload)
  if not comm.socketServerSuccessful() then
    return nil
  end
  local resp = comm.socketServerResponse()
  if resp == nil or resp == "" then
    return nil
  end
  return resp
end

-- ---- Real-Time 68000 Hardware Hitbox Debug Renderer (Advanced Debug Mode / [H] toggle) ----
local function draw_debug_obj_boxes(base, is_sub, buckets)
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
  if sx < -96 or sx > 416 or sy < -64 or sy > 288 then return end
  local draw_dx = memory.read_s16_be(base + 0x28)
  local draw_dy = memory.read_s16_be(base + 0x2A)
  local sc_raw = memory.read_u16_be(base + 0x3E)
  local sc = (sc_raw >= 0x80 and sc_raw <= 0x140) and (sc_raw / 256.0) or 1.0
  local attr_hi = memory.read_u8(base + 0x24)
  local hflip = (attr_hi & 0x08) ~= 0
  local vflip = (attr_hi & 0x10) ~= 0
  local p = htbl + off

  local function read_list(bucket_idx, max_n)
    local dst = buckets[bucket_idx]
    for _ = 1, max_n do
      local b0 = memory.read_u8(p); local b1 = memory.read_u8(p + 1)
      local b2 = memory.read_u8(p + 2); local b3 = memory.read_u8(p + 3)
      p = p + 4
      local hw = (b0 & 0x7F) * sc
      local cx = b1 - 0x80
      if hflip then cx = -cx end
      local hh = b2 * sc
      local cy = b3 - 0x80
      if vflip then cy = -cy end
      local bx_c = sx + (draw_dx + cx) * sc
      local by_c = sy + (draw_dy + cy) * sc
      if hw >= 1 and hh >= 1 then
        local x0 = math.floor(bx_c - hw + 0.5)
        local y0 = math.floor(by_c - hh + 0.5)
        local x1 = math.floor(bx_c + hw + 0.5)
        local y1 = math.floor(by_c + hh + 0.5)
        if x1 >= 0 and x0 < 320 and y1 >= 16 and y0 < 208 then
          dst[#dst + 1] = { x0, y0, x1, y1 }
        end
      end
      if (b0 & 0x80) ~= 0 then break end
    end
  end

  if (flg & 0x40) ~= 0 then p = p + 4; read_list(is_sub and 5 or 4, 6) end
  if (flg & 0x20) ~= 0 then read_list(3, 6) end
  if (flg & 0x10) ~= 0 then read_list(2, 6) end
  if (flg & 0x08) ~= 0 and (not is_sub) then read_list(1, 1) end
end

local function draw_all_debug_hitboxes()
  local buckets = { {}, {}, {}, {}, {} }
  for _, fbase in ipairs(SLOT_BASES) do
    draw_debug_obj_boxes(fbase, false, buckets)
    for sub = 1, 3 do
      draw_debug_obj_boxes(fbase + sub * 0x100, true, buckets)
    end
  end
  local styles = {
    { 0xDD33EE88, 0x2622DD77 }, -- 1: Pushbox (Green)
    { 0xEE33AAFF, 0x382288FF }, -- 2: Hurtbox (Blue)
    { 0xCCFFDD33, 0x24FFDD33 }, -- 3: Guard (Yellow)
    { 0xFFFF3344, 0x5CFF2233 }, -- 4: Fighter Attack (Red)
    { 0xFFFF6622, 0x5CFF6622 }, -- 5: Projectile Attack (Orange-Red)
  }
  for k = 1, 5 do
    local col_l, col_f = styles[k][1], styles[k][2]
    for _, r in ipairs(buckets[k]) do
      gui.drawBox(r[1], r[2], r[3], r[4], col_l, col_f)
    end
  end
end

-- ---- Standalone 60fps Bit-Exact Replay Player Mode -------------------------
local function run_replay_mode()
  local rep_path = cfg.replay_file or ""
  local fh = io.open(rep_path, "rb")
  if not fh then
    gui.text(8, 8, "Replay file missing: " .. tostring(rep_path), 0xFFFF6060, "bottomleft")
    return
  end
  local raw = fh:read("*a") or ""
  fh:close()
  local rec_ports = (cfg.rec_ports == 4) and 4 or 2
  local stride = rec_ports * 2
  local total_frames = math.floor(#raw / stride)
  if total_frames <= 0 then
    return
  end

  local start_state_path = cfg.replay_start_state or ""
  local use_start_state = (start_state_path ~= "") and file_exists(start_state_path)
  local verify_out = cfg.replay_verify_out or ""
  local is_verify = (verify_out ~= "")
  local rep_ai_p1 = cfg.ai_p1 == true
  local rep_ai_p2 = cfg.ai_p2 == true
  local badge = cfg.ai_badge or "AI"
  local show_osd = true
  local show_hitboxes = (cfg.debug_hitboxes == true)
  local paused = false
  local prev_space = false
  local prev_f5 = false
  local prev_f10 = false
  local prev_h = false
  local idx = 1
  local round_patch_frames = 0
  local finished = false

  local function restart_replay()
    if use_start_state then
      emu.limitframerate(false)
      client.SetSoundOn(false)
      savestate.load(start_state_path)
      round_patch_frames = 24  -- start savestate already has settled teams & ports!
    else
      direct_build_match(false)
      round_patch_frames = 0
    end
    if is_verify then
      emu.limitframerate(false)
      client.SetSoundOn(false)
    else
      enforce_realtime_av()
    end
    idx = 1
    finished = false
    paused = false
  end

  local function fmt_sec(f)
    local s = math.floor(f / 60)
    return string.format("%02d:%02d", math.floor(s / 60), s % 60)
  end

  restart_replay()

  while true do
    if not is_verify then
      local keys = input.get()
      local cur_sp = keys["Space"] == true
      if cur_sp and not prev_space and not finished then
        paused = not paused
      end
      prev_space = cur_sp

      local cur_f5 = keys["F5"] == true
      if cur_f5 and not prev_f5 then
        restart_replay()
      end
      prev_f5 = cur_f5

      local cur_f10 = keys["F10"] == true
      if cur_f10 and not prev_f10 then
        show_osd = not show_osd
      end
      prev_f10 = cur_f10

      local cur_h = keys["H"] == true
      if cur_h and not prev_h then
        show_hitboxes = not show_hitboxes
      end
      prev_h = cur_h
    end

    if paused then
      gui.clearGraphics()
      local _, _, nf_p, _ = read_battle_state()
      if nf_p >= 2 and memory.read_s16_be(0xFF8408) > 0 then
        draw_ai_hud_badges(nf_p, rep_ai_p1, rep_ai_p2, badge)
        if show_hitboxes then draw_all_debug_hitboxes() end
      end
      if show_osd then
        gui.text(8, 8, string.format("[REPLAY PAUSED %s / %s] Space:Resume | F5:Restart | H:Hitbox:%s | F10:Hide", fmt_sec(idx - 1), fmt_sec(total_frames), show_hitboxes and "ON" or "OFF"), 0xFFFFE040, "bottomleft")
      end
      emu.yield()
    elseif finished and not is_verify then
      gui.clearGraphics()
      local _, _, nf_fin, _ = read_battle_state()
      if nf_fin >= 2 and memory.read_s16_be(0xFF8408) > 0 then
        draw_ai_hud_badges(nf_fin, rep_ai_p1, rep_ai_p2, badge)
        if show_hitboxes then draw_all_debug_hitboxes() end
      end
      if show_osd then
        gui.text(8, 8, string.format("[REPLAY FINISHED %s] F5:Rewatch | F10:Hide | Close window to exit", fmt_sec(total_frames)), 0xFFFFE040, "bottomleft")
      end
      emu.yield()
    else
      local fighters, _, n_fighters, _ = read_battle_state()
      if not use_start_state then
        if n_fighters >= 2 then
          if cfg.flexible_roster == true and type(cfg.slot_ctrls) == "table" then
            for si = 1, 4 do
              local b = SLOT_BASES[si]
              if memory.read_u16_be(b + 0x04) == 0x100 then
                local cv = cfg.slot_ctrls[si] or 0
                local want = (cv >= 1 and cv <= 4) and (cv - 1) or 0xFF
                if memory.read_u8(b + 0x76) ~= want then
                  memory.write_u8(b + 0x76, want)
                end
              end
            end
          else
            if rep_ai_p2 and memory.read_u16_be(0xFF9004) == 0x100 and memory.read_u8(0xFF9076) ~= 1 then
              memory.write_u8(0xFF9076, 1)
            end
            if rep_ai_p1 and memory.read_u16_be(0xFF8404) == 0x100 and memory.read_u8(0xFF8476) ~= 0 then
              memory.write_u8(0xFF8476, 0)
            end
          end
        end
        if n_fighters == 4 and (cfg.flexible_roster == true or mode == "1v3" or mode == "2v2" or mode == "ffa") then
          if round_patch_frames < 24 then
            patch_teams_if_needed(mode, n_fighters)
            round_patch_frames = round_patch_frames + 1
          end
        else
          round_patch_frames = 0
        end
      end

      if idx <= total_frames then
        local off = (idx - 1) * stride + 1
        local b1, b2, b3, b4 = string.byte(raw, off, off + 3)
        local p1_m = (b1 or 0) + (b2 or 0) * 256
        local p2_m = (b3 or 0) + (b4 or 0) * 256
        joypad.set(mask_to_pad(p1_m), 1)
        joypad.set(mask_to_pad(p2_m), 2)
        if rec_ports == 4 then
          local b5, b6, b7, b8 = string.byte(raw, off + 4, off + 7)
          local p3_m = (b5 or 0) + (b6 or 0) * 256
          local p4_m = (b7 or 0) + (b8 or 0) * 256
          pcall(joypad.set, mask_to_pad(p3_m), 3)
          pcall(joypad.set, mask_to_pad(p4_m), 4)
        end
        idx = idx + 1
      else
        joypad.set(EMPTY_PAD, 1)
        joypad.set(EMPTY_PAD, 2)
        if rec_ports == 4 then
          pcall(joypad.set, EMPTY_PAD, 3)
          pcall(joypad.set, EMPTY_PAD, 4)
        end
        finished = true
      end

      if not is_verify then
        gui.clearGraphics()
        if n_fighters >= 2 and memory.read_s16_be(0xFF8408) > 0 then
          draw_ai_hud_badges(n_fighters, rep_ai_p1, rep_ai_p2, badge)
          if show_hitboxes then draw_all_debug_hitboxes() end
        end
        if show_osd then
          gui.text(8, 8, string.format("[REPLAY %s / %s] Space:Pause | F5:Restart | H:Hitbox:%s | F10:Hide", fmt_sec(math.min(idx - 1, total_frames)), fmt_sec(total_frames), show_hitboxes and "ON" or "OFF"), 0xFF80F0FF, "bottomleft")
        end
      end

      if not finished then
        emu.frameadvance()
      end

      if idx > total_frames then
        finished = true
        if is_verify then
          local end_f, _, _, _ = read_battle_state()
          local out_fh = io.open(verify_out, "w")
          if out_fh then
            out_fh:write(string.format('{"total_frames":%d,"fighters":[%s]}', total_frames, table.concat(end_f, ",")))
            out_fh:close()
          end
          client.exit()
          return
        end
      end
    end
  end
end

-- ---- Startup ---------------------------------------------------------------
math.randomseed(os.time() + (cfg.seed or 0))
math.random(); math.random()
if cfg.mod_patch and cfg.mod_patch ~= "" then
  apply_yyhpatch_in_ram(cfg.mod_patch)
end
memory.usememorydomain("M68K BUS")

if cfg.replay_mode == true then
  run_replay_mode()
  return
end

comm.socketServerSetTimeout(15000)

local hello_resp = send_recv(string.format('{"type":"hello","mode":"%s"}', tostring(mode)))
if not hello_resp then
  return
end

local toast_msg = ""
local toast_timer = 0
local compat_manual = cfg.compat_manual == true
local record_replay = (cfg.record_replay == true)
local rec_buf = {}
local rec_active = false
local ko_tail_active = false
local ko_tail_frames = 0
local KO_TAIL_MAX = 120
local last_valid_fighters = {}

local ai_p1 = cfg.ai_p1 == true
local ai_p2 = cfg.ai_p2 == true
local ai_ports = { ai_p1, ai_p2, false, false }
if type(cfg.ai_ports) == "table" then
  for p = 1, 4 do
    ai_ports[p] = (cfg.ai_ports[p] == true)
  end
  ai_p1 = ai_ports[1]
  ai_p2 = ai_ports[2]
end
local toggle_port = cfg.toggle_port or 2

local function any_ai_active()
  return ai_ports[1] or ai_ports[2] or ai_ports[3] or ai_ports[4]
end

local function flush_rec_json()
  if #rec_buf == 0 then return "[]" end
  local s = "[" .. table.concat(rec_buf, ",") .. "]"
  rec_buf = {}
  return s
end

local function read_live_match_meta()
  local slots = { 0, 0, 0, 0 }
  local teams = { 0, 0, 0, 0 }
  local team_counts = {}
  local distinct_teams = 0
  local n_active = 0
  for i = 1, 4 do
    local b = SLOT_BASES[i]
    if memory.read_u16_be(b + 0x04) == 0x100 then
      local t = memory.read_u8(b + 0x6F)
      local cid = memory.read_u16_be(b + 0x20)
      if t > 0 and cid >= 14 and cid <= 34 and (cid % 2 == 0) then
        slots[i] = math.floor((cid - 12) / 2)
        teams[i] = t
        n_active = n_active + 1
        if not team_counts[t] then
          team_counts[t] = 0
          distinct_teams = distinct_teams + 1
        end
        team_counts[t] = team_counts[t] + 1
      end
    end
  end

  local inferred_mode = tostring(mode)
  if n_active == 2 then
    inferred_mode = (ai_p1 and ai_p2) and "ai_vs_ai" or "1v1"
  elseif n_active == 4 then
    local t0 = teams[1]
    if distinct_teams == 2 and t0 > 0 and team_counts[t0] == 1 then
      inferred_mode = "1v3"
    elseif distinct_teams == 2 and t0 > 0 and team_counts[t0] == 2 then
      inferred_mode = "2v2"
    else
      inferred_mode = "4p"
    end
  elseif n_active == 3 then
    inferred_mode = (distinct_teams == 2) and "1v2" or "3p"
  end

  local st = memory.read_u8(0xFFA061)
  return inferred_mode, slots, teams, st
end

local function format_match_desc(m_mode, slots, teams, st)
  local st_num = math.floor((st or 0) / 2) + 1
  if m_mode == "1v1" or m_mode == "ai_vs_ai" then
    local opp = slots[4]
    if opp == 0 then
      for i = 2, 4 do if slots[i] > 0 then opp = slots[i]; break end end
    end
    return string.format("%s vs %s (Stage %d)", CHAR_SHORT[slots[1]] or "?", CHAR_SHORT[opp] or "?", st_num)
  elseif m_mode == "2v2" then
    local t1, t2 = {}, {}
    local ref = (teams and teams[1] and teams[1] > 0) and teams[1] or 1
    for i = 1, 4 do
      if slots[i] > 0 then
        if teams and teams[i] == ref then t1[#t1 + 1] = CHAR_SHORT[slots[i]] or "?"
        else t2[#t2 + 1] = CHAR_SHORT[slots[i]] or "?" end
      end
    end
    return string.format("%s vs %s (Stage %d)", table.concat(t1, "+"), table.concat(t2, "+"), st_num)
  elseif m_mode == "1v3" or m_mode == "1v2" then
    local foes = {}
    for i = 2, 4 do if slots[i] > 0 then foes[#foes + 1] = CHAR_SHORT[slots[i]] or "?" end end
    return string.format("%s vs %s (Stage %d)", CHAR_SHORT[slots[1]] or "?", table.concat(foes, "/"), st_num)
  else
    local all = {}
    for i = 1, 4 do if slots[i] > 0 then all[#all + 1] = CHAR_SHORT[slots[i]] or "?" end end
    return string.format("%s (Stage %d)", table.concat(all, "/"), st_num)
  end
end

local function notify_match_start(m_mode, slots, teams, st, anchor, state_file)
  rec_buf = {}
  ko_tail_active = false
  ko_tail_frames = 0
  last_valid_fighters = {}
  rec_active = record_replay
  if record_replay then
    local safe_sf = tostring(state_file or ""):gsub("\\", "/")
    send_recv(string.format(
      '{"type":"match_start","anchor":"%s","state_file":"%s","mode":"%s","slots":[%d,%d,%d,%d],"teams":[%d,%d,%d,%d],"stage":%d,"ai_p1":%s,"ai_p2":%s}',
      tostring(anchor or "direct_build"),
      safe_sf,
      tostring(m_mode),
      slots[1] or 0, slots[2] or 0, slots[3] or 0, slots[4] or 0,
      teams[1] or 0, teams[2] or 0, teams[3] or 0, teams[4] or 0,
      st or 0,
      ai_p1 and "true" or "false", ai_p2 and "true" or "false"
    ))
  end
end

local function default_teams_for_mode(m_mode)
  if cfg.flexible_roster == true and type(cfg.slot_teams) == "table" then
    return { cfg.slot_teams[1] or 0, cfg.slot_teams[2] or 0, cfg.slot_teams[3] or 0, cfg.slot_teams[4] or 0 }
  end
  if m_mode == "1v1" or m_mode == "ai_vs_ai" then return { 1, 0, 0, 4 } end
  if m_mode == "ffa" then return { 1, 2, 3, 4 } end
  if m_mode == "2v2" then return { 1, 2, 2, 1 } end
  return { 1, 2, 2, 2 }
end

if not compat_manual then
  local ok_build, build_desc, i0, i1, i2, i3, st = direct_build_match(false)
  enforce_realtime_av()
  if ok_build then
    toast_msg = "Match Ready: " .. build_desc
    toast_timer = 180
    notify_match_start(mode, { i0, i1, i2, i3 }, default_teams_for_mode(mode), st, "direct_build", "")
  end
else
  enforce_realtime_av()
  toast_msg = "Manual Mode: Pick fighters in game, AI & Auto-Replay engage in battle"
  toast_timer = 240
end

-- ---- Main 60fps Realtime Loop ----------------------------------------------
local q_p1 = { 0, 0, 0, 0 }
local q_p2 = { 0, 0, 0, 0 }
local q_p3 = { 0, 0, 0, 0 }
local q_p4 = { 0, 0, 0, 0 }
local q_idx = 5
local was_in_battle = false
local in_battle_frames = 0
local round_patch_frames = 0
local intro_frames = 0
local init_x0 = nil
local battle_frames = 0
local prev_f11 = false
local prev_f10 = false
local prev_f9 = false
local prev_f5 = false
local prev_h = false
local show_osd = true
local show_hitboxes = (cfg.debug_hitboxes == true)
local last_hud = cfg.hud_label or ""

local function finalize_recording(reason, end_fighters)
  rec_active = false
  ko_tail_active = false
  ko_tail_frames = 0
  last_hud = cfg.hud_label or ""
  local ef = (end_fighters and #end_fighters > 0) and end_fighters or last_valid_fighters
  local resp = send_recv(string.format(
    '{"type":"reset","reason":"%s","rec":%s,"fighters":[%s]}',
    tostring(reason or "round_end"),
    flush_rec_json(),
    table.concat(ef or {}, ",")
  ))
  last_valid_fighters = {}
  return resp
end

local function rebuild_instant(force_random_foes)
  local end_f, _, _, _ = read_battle_state()
  if was_in_battle or rec_active or ko_tail_active or (#rec_buf > 0) then
    was_in_battle = false
    in_battle_frames = 0
    finalize_recording("rematch", (#end_f >= 2) and end_f or last_valid_fighters)
  end
  local ok_b, desc, i0, i1, i2, i3, st = direct_build_match(force_random_foes)
  enforce_realtime_av()
  intro_frames = 0
  init_x0 = nil
  round_patch_frames = 0
  q_idx = 5
  q_p1 = { 0, 0, 0, 0 }
  q_p2 = { 0, 0, 0, 0 }
  if ok_b then
    toast_msg = (force_random_foes and "F9 Random: " or "F5 Rematch: ") .. desc
    toast_timer = 160
    notify_match_start(mode, { i0, i1, i2, i3 }, default_teams_for_mode(mode), st, "direct_build", "")
  end
end

local loop_tick = 0
while true do
  loop_tick = loop_tick + 1
  if loop_tick == 1 then
    enforce_realtime_av()
  end

  -- 1. Live hotkeys: F5 instant rematch, F9 instant random opponents + stage, F10 toggle OSD, F11 toggle AI
  local keys = input.get()
  local cur_f11 = keys["F11"] == true
  if cur_f11 and not prev_f11 then
    local tp = toggle_port
    if tp < 1 or tp > 4 then tp = 2 end
    ai_ports[tp] = not ai_ports[tp]
    ai_p1 = ai_ports[1]
    ai_p2 = ai_ports[2]
    toast_msg = string.format("%dP AI: %s", tp, ai_ports[tp] and "ON" or "OFF (HUMAN)")
    toast_timer = 150
    q_idx = 5
  end
  prev_f11 = cur_f11

  local cur_f10 = keys["F10"] == true
  if cur_f10 and not prev_f10 then
    show_osd = not show_osd
  end
  prev_f10 = cur_f10

  local cur_f5 = keys["F5"] == true
  if cur_f5 and not prev_f5 and not compat_manual then
    rebuild_instant(false)
  end
  prev_f5 = cur_f5

  local cur_f9 = keys["F9"] == true
  if cur_f9 and not prev_f9 and not compat_manual then
    rebuild_instant(true)
  end
  prev_f9 = cur_f9

  local cur_h = keys["H"] == true
  if cur_h and not prev_h then
    show_hitboxes = not show_hitboxes
    toast_msg = "Hitbox Debug: " .. (show_hitboxes and "ON" or "OFF")
    toast_timer = 110
  end
  prev_h = cur_h

  -- 2. Read M68K RAM fighter state & master scene ID (0x0040=Training, 0x001A=Attract Demo)
  local fighters, objects, n_fighters, alive_teams = read_battle_state()
  local scene_id = memory.read_u16_be(0xFFF580)
  local is_training_or_demo = (scene_id == 0x0040) or (scene_id == 0x001A)

  -- Safety net: ensure AI/Human/ROM-CPU control bytes (+0x76) stay locked to configured roster
  -- (NEVER hijack Training Mode dummy or Title Screen Attract Demo!)
  if n_fighters >= 2 and (not is_training_or_demo) then
    if cfg.flexible_roster == true and type(cfg.slot_ctrls) == "table" then
      for idx = 1, 4 do
        local b = SLOT_BASES[idx]
        if memory.read_u16_be(b + 0x04) == 0x100 then
          local cval = cfg.slot_ctrls[idx] or 0
          local want = (cval >= 1 and cval <= 4) and (cval - 1) or 0xFF
          if memory.read_u8(b + 0x76) ~= want then
            memory.write_u8(b + 0x76, want)
          end
        end
      end
    else
      if ai_p2 and memory.read_u16_be(0xFF9004) == 0x100 and memory.read_u8(0xFF9076) ~= 1 then
        memory.write_u8(0xFF9076, 1)
      end
      if ai_p1 and memory.read_u16_be(0xFF8404) == 0x100 and memory.read_u8(0xFF8476) ~= 0 then
        memory.write_u8(0xFF8476, 0)
      end
    end
  end

  -- Keep 4P teams locked cleanly (both direct-built and any native continuation)
  if n_fighters == 4 and (cfg.flexible_roster == true or mode == "1v3" or mode == "2v2" or mode == "ffa") then
    if round_patch_frames < 24 then
      patch_teams_if_needed(mode, n_fighters)
      round_patch_frames = round_patch_frames + 1
      fighters, objects, n_fighters, alive_teams = read_battle_state()
    end
  else
    round_patch_frames = 0
  end

  local in_battle = (n_fighters >= 2) and (alive_teams >= 2) and (not is_training_or_demo)

  if in_battle then
    -- If a new round/match started while previous post-KO tail was still active, finalize previous replay first!
    if ko_tail_active then
      local r = finalize_recording("round_end", last_valid_fighters)
      if not r then break end
    end

    if not was_in_battle then
      was_in_battle = true
      in_battle_frames = 0
      intro_frames = 0
      init_x0 = memory.read_s16_be(0xFF8408)
    end
    in_battle_frames = in_battle_frames + 1
    last_valid_fighters = fighters

    local cur_x0 = memory.read_s16_be(0xFF8408)
    if (not init_x0 or init_x0 == 0) and cur_x0 > 0 then
      init_x0 = cur_x0
    end
    local cur_hp0 = memory.read_s16_be(0xFF8478)
    local intro_limit = (n_fighters == 4) and 288 or 274
    local playable = (intro_frames >= intro_limit) or (init_x0 and init_x0 > 0 and cur_x0 ~= init_x0) or (cur_hp0 < 223)

    -- AUTO-MONITOR: Automatically capture & record ANY match started in-game (in-game Rematch, Character Select, Tournament, or Manual Entry)!
    -- Wait until frame 26 of battle (after team patching & ROM init settle, still ~4s before FIGHT!) or first playable frame.
    if record_replay and (not rec_active) and (in_battle_frames >= 26 or (playable and in_battle_frames >= 2)) then
      local live_mode, live_slots, live_teams, live_st = read_live_match_meta()
      local auto_state_path = temp_dir .. "/yyh_auto_start.state"
      savestate.save(auto_state_path)
      notify_match_start(live_mode, live_slots, live_teams, live_st, "savestate", auto_state_path)
      if toast_timer <= 0 then
        toast_msg = "Auto-Rec: " .. format_match_desc(live_mode, live_slots, live_teams, live_st)
        toast_timer = 140
      end
    end

    if not playable then
      -- Lock AI-controlled ports to neutral during "READY... FIGHT!" intro so stray keys never leak!
      if ai_ports[1] then joypad.set(EMPTY_PAD, 1) end
      if ai_ports[2] then joypad.set(EMPTY_PAD, 2) end
      if ai_ports[3] then pcall(joypad.set, EMPTY_PAD, 3) end
      if ai_ports[4] then pcall(joypad.set, EMPTY_PAD, 4) end
      if cur_x0 > 0 then
        intro_frames = intro_frames + 1
      end
      if rec_active and #rec_buf >= 64 then
        send_recv(string.format('{"type":"rec_chunk","rec":%s}', flush_rec_json()))
      end
    else
      battle_frames = battle_frames + 1

      if any_ai_active() then
        if q_idx > 4 then
          local payload = string.format(
            '{"type":"step","frame":%d,"ai_p1":%s,"ai_p2":%s,"ai_ports":[%s,%s,%s,%s],"rec":%s,"fighters":[%s],"objects":[%s]}',
            emu.framecount(),
            ai_ports[1] and "true" or "false",
            ai_ports[2] and "true" or "false",
            ai_ports[1] and "true" or "false",
            ai_ports[2] and "true" or "false",
            ai_ports[3] and "true" or "false",
            ai_ports[4] and "true" or "false",
            flush_rec_json(),
            table.concat(fighters, ","),
            table.concat(objects, ",")
          )
          local resp = send_recv(payload)
          if not resp then
            break
          end
          if resp:find('"quit"%s*:%s*true') then
            break
          end
          local p1_arr = parse_int_array(resp, "p1")
          local p2_arr = parse_int_array(resp, "p2")
          local p3_arr = parse_int_array(resp, "p3")
          local p4_arr = parse_int_array(resp, "p4")
          if p1_arr and #p1_arr >= 4 then q_p1 = p1_arr else q_p1 = { 0, 0, 0, 0 } end
          if p2_arr and #p2_arr >= 4 then q_p2 = p2_arr else q_p2 = { 0, 0, 0, 0 } end
          if p3_arr and #p3_arr >= 4 then q_p3 = p3_arr else q_p3 = { 0, 0, 0, 0 } end
          if p4_arr and #p4_arr >= 4 then q_p4 = p4_arr else q_p4 = { 0, 0, 0, 0 } end
          local hud = parse_string_field(resp, "hud")
          if hud and hud ~= "" then last_hud = hud end
          q_idx = 1
        end

        if ai_ports[1] then joypad.set(mask_to_pad(q_p1[q_idx]), 1) end
        if ai_ports[2] then joypad.set(mask_to_pad(q_p2[q_idx]), 2) end
        if ai_ports[3] then pcall(joypad.set, mask_to_pad(q_p3[q_idx]), 3) end
        if ai_ports[4] then pcall(joypad.set, mask_to_pad(q_p4[q_idx]), 4) end
        q_idx = q_idx + 1
      elseif record_replay and rec_active and #rec_buf >= 32 then
        -- Even when AI is paused (F11 human-only), periodically flush recorded frames
        send_recv(string.format('{"type":"rec_chunk","rec":%s}', flush_rec_json()))
      end
    end
  else
    if was_in_battle then
      was_in_battle = false
      in_battle_frames = 0
      intro_frames = 0
      init_x0 = nil
      q_idx = 5
      q_p1 = { 0, 0, 0, 0 }
      q_p2 = { 0, 0, 0, 0 }
      if n_fighters >= 2 then
        last_valid_fighters = fighters
      end
      if rec_active and n_fighters >= 2 and (not headless_test) then
        -- Keep recording ~2.0s of dramatic slow-mo KO finish (stopping early if game leaves arena!)
        ko_tail_active = true
        ko_tail_frames = 0
      else
        local resp = finalize_recording("round_end", (n_fighters >= 2) and fighters or last_valid_fighters)
        if not resp then
          break
        end
      end
    elseif ko_tail_active then
      if n_fighters >= 2 then
        last_valid_fighters = fighters
        ko_tail_frames = ko_tail_frames + 1
        if ko_tail_frames >= KO_TAIL_MAX then
          local resp = finalize_recording("round_end", fighters)
          if not resp then
            break
          end
        elseif #rec_buf >= 32 then
          local resp = send_recv(string.format('{"type":"rec_chunk","rec":%s}', flush_rec_json()))
          if not resp then
            break
          end
        end
      else
        -- Exited battle arena before KO tail elapsed -> finalize immediately without menu frames!
        local resp = finalize_recording("round_end", last_valid_fighters)
        if not resp then
          break
        end
      end
    end
  end

  -- 3. Pixel-exact HUD version badge + optional Real-Time 68000 Hitbox Debug Overlay
  gui.clearGraphics()
  if n_fighters >= 2 and memory.read_s16_be(0xFF8408) > 0 then
    if ai_p1 or ai_p2 then
      draw_ai_hud_badges(n_fighters, ai_p1, ai_p2, cfg.ai_badge or "AI")
    end
    if show_hitboxes then
      draw_all_debug_hitboxes()
    end
  end

  -- 4. Crisp bottom-left OSD (never blocks HP/Spirit HUD; toggle with F10 for clean recording!)
  if (not headless_test) and show_osd then
    local ai_state
    if mode == "1v3" then
      ai_state = ai_p1 and "1P AI:ON" or "1P:HUMAN"
    elseif mode == "ai_vs_ai" then
      ai_state = (ai_p1 and "P1:AI" or "P1:YOU") .. " vs P2:AI"
    else
      ai_state = ai_p2 and "AI:ON" or "AI:OFF"
    end
    local hint = compat_manual and "F10:Hide | F11:Toggle AI" or "F5:Rematch | F9:Rand | F10:Hide | F11:AI"
    local line = string.format("[%s] %s | %s", ai_state, last_hud, hint)
    if toast_timer > 0 then
      toast_timer = toast_timer - 1
      line = ">> " .. toast_msg .. " <<"
    end
    gui.text(8, 8, line, (toast_timer > 0) and 0xFFFFE040 or 0xFF80F0FF, "bottomleft")
  elseif (not headless_test) and toast_timer > 0 then
    toast_timer = toast_timer - 1
  end

  emu.frameadvance()

  if rec_active then
    rec_buf[#rec_buf + 1] = pad_to_mask(joypad.get(1))
    rec_buf[#rec_buf + 1] = pad_to_mask(joypad.get(2))
    if cfg.rec_ports == 4 then
      local ok3, p3 = pcall(joypad.get, 3)
      local ok4, p4 = pcall(joypad.get, 4)
      rec_buf[#rec_buf + 1] = ok3 and pad_to_mask(p3) or 0
      rec_buf[#rec_buf + 1] = ok4 and pad_to_mask(p4) or 0
    end
  end

  if headless_test and battle_frames >= cfg.test_frames then
    local end_f, _, _, _ = read_battle_state()
    rec_active = false
    ko_tail_active = false
    send_recv(string.format(
      '{"type":"done","battle_frames":%d,"rec":%s,"fighters":[%s]}',
      battle_frames, flush_rec_json(), table.concat((#end_f >= 2) and end_f or last_valid_fighters, ",")
    ))
    client.exit()
    break
  end
end
