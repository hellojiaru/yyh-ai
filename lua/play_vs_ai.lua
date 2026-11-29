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

local build_state_path = cfg.build_state or ""
local mode = cfg.mode or "1v1"

-- Direct M68K RAM match constructor: ZERO simulated menu clicks, ZERO cursor inputs!
local function direct_build_match(force_random_foes)
  if not file_exists(build_state_path) then
    return false, "Missing builder savestate"
  end

  emu.limitframerate(false)
  client.SetSoundOn(false)
  savestate.load(build_state_path)

  local used = {}
  -- Seed used table with any fixed (non-random) picks first so random slots don't collide with them
  if not force_random_foes then
    for _, k in ipairs({ "s0", "s1", "s2", "s3" }) do
      local v = cfg[k]
      if v and v >= 1 and v <= 11 then used[v] = true end
    end
  end

  local rand_p1 = force_random_foes and (mode == "ai_vs_ai")
  local i0, i1, i2, i3
  local st = resolve_stage(cfg.stage, force_random_foes)

  if mode == "1v1" or mode == "ai_vs_ai" then
    i0 = resolve_char(cfg.s0, used, rand_p1)
    i3 = resolve_char(cfg.s3, used, force_random_foes)
    -- Direct write to ROM match-builder struct (2P native mode)
    memory.write_u8(0xFFA100, i0)
    memory.write_u8(0xFFA101, 0)
    memory.write_u8(0xFFA102, 0)
    memory.write_u8(0xFFA103, i3)
    memory.write_u8(0xFFA10C, 1)
    memory.write_u8(0xFFA10D, 0)
    memory.write_u8(0xFFA10E, 0)
    memory.write_u8(0xFFA10F, 4)
    memory.write_u8(0xFFA110, i0)
    memory.write_u8(0xFFA111, i3)
    memory.write_u8(0xFFA112, 0)
    memory.write_u8(0xFFA113, 0)
    memory.write_u8(0xFFA140, i0)
    memory.write_u8(0xFFA141, i3)
    memory.write_u8(0xFFA142, 0)
    memory.write_u8(0xFFA143, 0)
    memory.write_u8(0xFFA061, st)
  elseif mode == "2v2" then
    i0 = resolve_char(cfg.s0, used, false)
    i3 = resolve_char(cfg.s3, used, force_random_foes)
    i1 = resolve_char(cfg.s1, used, force_random_foes)
    i2 = resolve_char(cfg.s2, used, force_random_foes)
    -- Direct write to ROM match-builder struct (4P 2v2: 1P+2P Team 1 vs 2 CP Team 2)
    memory.write_u8(0xFFA100, i0)
    memory.write_u8(0xFFA101, i1)
    memory.write_u8(0xFFA102, i2)
    memory.write_u8(0xFFA103, i3)
    memory.write_u8(0xFFA10C, 1)
    memory.write_u8(0xFFA10D, 2)
    memory.write_u8(0xFFA10E, 2)
    memory.write_u8(0xFFA10F, 1)
    memory.write_u8(0xFFA110, i0)
    memory.write_u8(0xFFA111, i3)
    memory.write_u8(0xFFA112, 0)
    memory.write_u8(0xFFA113, 0)
    memory.write_u8(0xFFA140, i0)
    memory.write_u8(0xFFA141, i3)
    memory.write_u8(0xFFA142, i1)
    memory.write_u8(0xFFA143, i2)
    memory.write_u8(0xFFA061, st)
  else
    -- 1v3: 1P (Team 1) vs 3 SUPER CP (Team 2)
    i0 = resolve_char(cfg.s0, used, false)
    i1 = resolve_char(cfg.s1, used, force_random_foes)
    i2 = resolve_char(cfg.s2, used, force_random_foes)
    i3 = resolve_char(cfg.s3, used, force_random_foes)
    memory.write_u8(0xFFA100, i0)
    memory.write_u8(0xFFA101, i1)
    memory.write_u8(0xFFA102, i2)
    memory.write_u8(0xFFA103, i3)
    memory.write_u8(0xFFA10C, 1)
    memory.write_u8(0xFFA10D, 2)
    memory.write_u8(0xFFA10E, 2)
    memory.write_u8(0xFFA10F, 2)
    memory.write_u8(0xFFA110, i0)
    memory.write_u8(0xFFA111, 0)
    memory.write_u8(0xFFA112, 0)
    memory.write_u8(0xFFA113, 0)
    memory.write_u8(0xFFA140, i0)
    memory.write_u8(0xFFA141, i3)
    memory.write_u8(0xFFA142, i1)
    memory.write_u8(0xFFA143, i2)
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
        local dizzy_timer = memory.read_u8(base + 0x85)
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
  if cur_mode == "1v3" then
    memory.write_u8(0xFF846F, 1)
    memory.write_u8(0xFF886F, 2)
    memory.write_u8(0xFF8C6F, 2)
    memory.write_u8(0xFF906F, 2)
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
  local total_frames = math.floor(#raw / 4)
  if total_frames <= 0 then
    return
  end

  local verify_out = cfg.replay_verify_out or ""
  local is_verify = (verify_out ~= "")
  local rep_ai_p1 = cfg.ai_p1 == true
  local rep_ai_p2 = cfg.ai_p2 == true
  local badge = cfg.ai_badge or "AI"
  local show_osd = true
  local paused = false
  local prev_space = false
  local prev_f5 = false
  local prev_f10 = false
  local idx = 1
  local round_patch_frames = 0
  local finished = false

  local function restart_replay()
    direct_build_match(false)
    if is_verify then
      emu.limitframerate(false)
      client.SetSoundOn(false)
    else
      enforce_realtime_av()
    end
    idx = 1
    round_patch_frames = 0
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
    end

    if paused then
      if show_osd then
        gui.text(8, 8, string.format("[REPLAY PAUSED %s / %s] Space:Resume | F5:Restart | F10:Hide", fmt_sec(idx - 1), fmt_sec(total_frames)), 0xFFFFE040, "bottomleft")
      end
      emu.yield()
    else
      local fighters, _, n_fighters, _ = read_battle_state()
      if n_fighters >= 2 then
        if rep_ai_p2 and memory.read_u16_be(0xFF9004) == 0x100 and memory.read_u8(0xFF9076) ~= 1 then
          memory.write_u8(0xFF9076, 1)
        end
        if rep_ai_p1 and memory.read_u16_be(0xFF8404) == 0x100 and memory.read_u8(0xFF8476) ~= 0 then
          memory.write_u8(0xFF8476, 0)
        end
      end
      if n_fighters == 4 and (mode == "1v3" or mode == "2v2") then
        if round_patch_frames < 24 then
          patch_teams_if_needed(mode, n_fighters)
          round_patch_frames = round_patch_frames + 1
        end
      else
        round_patch_frames = 0
      end

      if idx <= total_frames then
        local off = (idx - 1) * 4 + 1
        local b1, b2, b3, b4 = string.byte(raw, off, off + 3)
        local p1_m = (b1 or 0) + (b2 or 0) * 256
        local p2_m = (b3 or 0) + (b4 or 0) * 256
        joypad.set(mask_to_pad(p1_m), 1)
        joypad.set(mask_to_pad(p2_m), 2)
        idx = idx + 1
      else
        joypad.set(EMPTY_PAD, 1)
        joypad.set(EMPTY_PAD, 2)
        finished = true
      end

      if not is_verify then
        if n_fighters >= 2 then
          draw_ai_hud_badges(n_fighters, rep_ai_p1, rep_ai_p2, badge)
        end
        if show_osd then
          if finished then
            gui.text(8, 8, "[REPLAY FINISHED] F5:Rewatch | F10:Hide | Close window to exit", 0xFFFFE040, "bottomleft")
          else
            gui.text(8, 8, string.format("[REPLAY %s / %s] Space:Pause | F5:Restart | F10:Hide", fmt_sec(idx - 1), fmt_sec(total_frames)), 0xFF80F0FF, "bottomleft")
          end
        end
      end

      emu.frameadvance()

      if is_verify and idx > total_frames then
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

-- ---- Startup ---------------------------------------------------------------
math.randomseed(os.time() + (cfg.seed or 0))
math.random(); math.random()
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
local record_replay = (cfg.record_replay == true) and (not compat_manual)
local rec_buf = {}
local rec_active = false

local ai_p1 = cfg.ai_p1 == true
local ai_p2 = cfg.ai_p2 == true
local toggle_port = cfg.toggle_port or 2

local function flush_rec_json()
  if #rec_buf == 0 then return "[]" end
  local s = "[" .. table.concat(rec_buf, ",") .. "]"
  rec_buf = {}
  return s
end

local function notify_match_start(i0, i1, i2, i3, st)
  rec_buf = {}
  rec_active = record_replay
  if record_replay then
    send_recv(string.format(
      '{"type":"match_start","mode":"%s","slots":[%d,%d,%d,%d],"stage":%d,"ai_p1":%s,"ai_p2":%s}',
      tostring(mode), i0, i1, i2, i3, st,
      ai_p1 and "true" or "false", ai_p2 and "true" or "false"
    ))
  end
end

if not compat_manual then
  local ok_build, build_desc, i0, i1, i2, i3, st = direct_build_match(false)
  enforce_realtime_av()
  if ok_build then
    toast_msg = "Match Ready: " .. build_desc
    toast_timer = 180
    notify_match_start(i0, i1, i2, i3, st)
  end
else
  enforce_realtime_av()
  toast_msg = "Manual Mode: Pick fighters in game, AI auto-engages in battle"
  toast_timer = 240
end

-- ---- Main 60fps Realtime Loop ----------------------------------------------
local q_p1 = { 0, 0, 0, 0 }
local q_p2 = { 0, 0, 0, 0 }
local q_idx = 5
local was_in_battle = false
local round_patch_frames = 0
local intro_frames = 0
local init_x0 = nil
local battle_frames = 0
local prev_f11 = false
local prev_f10 = false
local prev_f9 = false
local prev_f5 = false
local show_osd = true
local last_hud = cfg.hud_label or ""

local function rebuild_instant(force_random_foes)
  local end_f, _, _, _ = read_battle_state()
  if was_in_battle or (#rec_buf > 0) then
    was_in_battle = false
    send_recv(string.format(
      '{"type":"reset","reason":"rematch","rec":%s,"fighters":[%s]}',
      flush_rec_json(), table.concat(end_f, ",")
    ))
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
    notify_match_start(i0, i1, i2, i3, st)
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
    if toggle_port == 1 then
      ai_p1 = not ai_p1
      toast_msg = ai_p1 and "1P AI: ON (AI Fighting)" or "1P AI: OFF (YOUR CONTROL!)"
    else
      ai_p2 = not ai_p2
      toast_msg = ai_p2 and "2P AI: ON (Active)" or "2P AI: PAUSED"
    end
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

  -- 2. Read M68K RAM fighter state
  local fighters, objects, n_fighters, alive_teams = read_battle_state()

  -- Safety net: ensure AI-controlled slots NEVER fall back to weak 1994 ROM CPU (0xFF)
  if n_fighters >= 2 then
    if ai_p2 and memory.read_u16_be(0xFF9004) == 0x100 and memory.read_u8(0xFF9076) ~= 1 then
      memory.write_u8(0xFF9076, 1)
    end
    if ai_p1 and memory.read_u16_be(0xFF8404) == 0x100 and memory.read_u8(0xFF8476) ~= 0 then
      memory.write_u8(0xFF8476, 0)
    end
  end

  -- Keep 4P teams locked cleanly (both direct-built and any native continuation)
  if n_fighters == 4 and (mode == "1v3" or mode == "2v2") then
    if round_patch_frames < 24 then
      patch_teams_if_needed(mode, n_fighters)
      round_patch_frames = round_patch_frames + 1
      fighters, objects, n_fighters, alive_teams = read_battle_state()
    end
  else
    round_patch_frames = 0
  end

  local in_battle = (n_fighters >= 2) and (alive_teams >= 2)

  if in_battle then
    if not was_in_battle then
      was_in_battle = true
      intro_frames = 0
      init_x0 = memory.read_s16_be(0xFF8408)
    end

    local cur_x0 = memory.read_s16_be(0xFF8408)
    if (not init_x0 or init_x0 == 0) and cur_x0 > 0 then
      init_x0 = cur_x0
    end
    local cur_hp0 = memory.read_s16_be(0xFF8478)
    local intro_limit = (n_fighters == 4) and 288 or 274
    local playable = (intro_frames >= intro_limit) or (init_x0 and init_x0 > 0 and cur_x0 ~= init_x0) or (cur_hp0 < 223)
    if not playable then
      -- Lock AI-controlled ports to neutral during "READY... FIGHT!" intro so stray keys never leak!
      if ai_p1 then joypad.set(EMPTY_PAD, 1) end
      if ai_p2 then joypad.set(EMPTY_PAD, 2) end
      if cur_x0 > 0 then
        intro_frames = intro_frames + 1
      end
    else
      battle_frames = battle_frames + 1

      if ai_p1 or ai_p2 then
        if q_idx > 4 then
          local payload = string.format(
            '{"type":"step","frame":%d,"ai_p1":%s,"ai_p2":%s,"rec":%s,"fighters":[%s],"objects":[%s]}',
            emu.framecount(),
            ai_p1 and "true" or "false",
            ai_p2 and "true" or "false",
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
          if p1_arr and #p1_arr >= 4 then q_p1 = p1_arr else q_p1 = { 0, 0, 0, 0 } end
          if p2_arr and #p2_arr >= 4 then q_p2 = p2_arr else q_p2 = { 0, 0, 0, 0 } end
          local hud = parse_string_field(resp, "hud")
          if hud and hud ~= "" then last_hud = hud end
          q_idx = 1
        end

        if ai_p1 then joypad.set(mask_to_pad(q_p1[q_idx]), 1) end
        if ai_p2 then joypad.set(mask_to_pad(q_p2[q_idx]), 2) end
        q_idx = q_idx + 1
      elseif record_replay and #rec_buf >= 32 then
        -- Even when AI is paused (F11 human-only), periodically flush recorded frames
        send_recv(string.format('{"type":"rec_chunk","rec":%s}', flush_rec_json()))
      end
    end
  else
    if was_in_battle then
      was_in_battle = false
      intro_frames = 0
      init_x0 = nil
      q_idx = 5
      q_p1 = { 0, 0, 0, 0 }
      q_p2 = { 0, 0, 0, 0 }
      rec_active = false
      local resp = send_recv(string.format(
        '{"type":"reset","reason":"round_end","rec":%s,"fighters":[%s]}',
        flush_rec_json(), table.concat(fighters, ",")
      ))
      if not resp then
        break
      end
    end
  end

  -- 3. Pixel-exact HUD version badge (replaces 1P/2P with e.g. "V3.3" / "V5.0" / "V6.4" when AI controls that slot!)
  if n_fighters >= 2 then
    draw_ai_hud_badges(n_fighters, ai_p1, ai_p2, cfg.ai_badge or "AI")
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
  end

  if headless_test and battle_frames >= cfg.test_frames then
    local end_f, _, _, _ = read_battle_state()
    rec_active = false
    send_recv(string.format(
      '{"type":"done","battle_frames":%d,"rec":%s,"fighters":[%s]}',
      battle_frames, flush_rec_json(), table.concat(end_f, ",")
    ))
    client.exit()
    break
  end
end
