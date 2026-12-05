-- Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
-- Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
-- See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
-- third-party platform/lobby integration, and rebranded redistribution are prohibited.
--
-- Zero-Savestate First-Run Bootstrapper for Yu Yu Hakusho: Makyou Toitsusen.
-- Generates local post-Stage-Select builder savestates (build_2p.state, build_4p_1h.state, build_4p_2h.state)
-- directly from the user's own ROM in ~3 seconds (zero pre-packaged savestates in release ZIP!).

local temp_dir = (os.getenv("TEMP") or "C:/Temp"):gsub("\\", "/")
local cfg = dofile(temp_dir .. "/yyh_bootstrap_cfg.lua")

memory.usememorydomain("M68K BUS")
emu.limitframerate(false)
client.SetSoundOn(false)

local EMPTY_PAD = {
  Up = false, Down = false, Left = false, Right = false,
  A = false, B = false, C = false,
  X = false, Y = false, Z = false,
  Start = false, Mode = false,
}

local function step_frames(n, p1_btn, p2_btn)
  local pad1 = {}
  local pad2 = {}
  for k, v in pairs(EMPTY_PAD) do pad1[k] = v; pad2[k] = v end
  if p1_btn then pad1[p1_btn] = true end
  if p2_btn then pad2[p2_btn] = true end
  for _ = 1, n do
    joypad.set(pad1, 1)
    joypad.set(pad2, 2)
    emu.frameadvance()
  end
end

local function tap1(btn, wait)
  step_frames(5, btn, nil)
  step_frames((wait or 23) + 1, nil, nil)
end

local function tap2(btn, wait)
  step_frames(5, nil, btn)
  step_frames((wait or 23) + 1, nil, nil)
end

local function write_status(ok, msg)
  local fh = io.open(cfg.status_out, "w")
  if fh then
    fh:write((ok and "OK: " or "ERR: ") .. tostring(msg) .. "\n")
    fh:close()
  end
end

-- 1. Cold boot -> Title -> Options -> SUPER difficulty (0xFFFF13 == 6) -> Battle Royale menu
step_frames(271, nil, nil)
tap1("Start", 23)
tap1("Down", 23)
tap1("Start", 23)
tap1("Left", 23)

-- Enter Options and set Difficulty = SUPER (3 -> byte 6 at 0xFFFF13)
tap1("Start", 23)
tap1("Down", 23)
tap1("Start", 75)
tap1("Right", 23)
tap1("Right", 23)
local diff = memory.read_u8(0xFFFF13)
if diff ~= 6 then
  write_status(false, "Expected SUPER difficulty (6), got " .. tostring(diff))
  client.exit()
  return
end
tap1("Start", 75)
tap1("Start", 75)
-- Select Battle Royale from Mode Menu (1 tap Down + Start)
tap1("Down", 23)
tap1("Start", 75)

local br_menu_tmp = temp_dir .. "/yyh_bs_br_menu.state"
savestate.save(br_menu_tmp)

-- Helper: wait until Stage Select is confirmed and ROM writes match-builder slots, then save state!
local function confirm_stage_and_save(out_path, expect_slots)
  -- Press Start on Stage Select
  step_frames(5, "Start", nil)
  local saved = false
  for _ = 1, 90 do
    step_frames(1, nil, nil)
    local a0 = memory.read_u8(0xFFA100)
    local a3 = memory.read_u8(0xFFA103)
    local f0 = memory.read_u16_be(0xFF8404)
    if a0 >= 1 and a0 <= 11 and a3 >= 1 and a3 <= 11 and f0 == 0 then
      local ok_extra = true
      if expect_slots == 4 then
        local a1 = memory.read_u8(0xFFA101)
        local a2 = memory.read_u8(0xFFA102)
        if not (a1 >= 1 and a1 <= 11 and a2 >= 1 and a2 <= 11) then
          ok_extra = false
        end
      end
      if ok_extra then
        -- Wait 3 frames so ROM's post-Stage-Select transition finishes cleanly before match init
        step_frames(3, nil, nil)
        savestate.save(out_path)
        saved = true
        break
      end
    end
  end
  return saved
end

-- 2. Build 2P (1v1 / ai_vs_ai): Battle Royale 2P -> 1P + 2P join -> pick chars -> Stage Select
savestate.load(br_menu_tmp)
tap1("Start", 75)   -- Battle Royale (cursor=2P)
tap1("Start", 75)   -- ENTRY screen
tap1("A", 23)       -- 1P joins
tap2("A", 23)       -- 2P joins
tap1("Start", 85)   -- Character Select
tap1("A", 30)       -- 1P picks Yusuke
tap2("Right", 18)   -- 2P moves 1 slot right
tap2("A", 85)       -- 2P picks -> Stage Select
if not confirm_stage_and_save(cfg.out_2p, 2) then
  write_status(false, "Failed to generate build_2p.state")
  client.exit()
  return
end

-- 3. Build 4P 1-Human (1v3): Battle Royale 4P -> 1P joins (3 SUPER CP) -> pick char -> Stage Select
savestate.load(br_menu_tmp)
tap1("Start", 75)   -- Battle Royale
tap1("Down", 23)    -- 3P
tap1("Down", 23)    -- 4P
tap1("Start", 75)   -- ENTRY screen
tap1("A", 23)       -- 1P joins only
tap1("Start", 85)   -- Character Select
tap1("A", 85)       -- 1P picks -> Stage Select
if not confirm_stage_and_save(cfg.out_4p_1h, 4) then
  write_status(false, "Failed to generate build_4p_1h.state")
  client.exit()
  return
end

-- 4. Build 4P 2-Human (2v2): Battle Royale 4P -> 1P + 2P join (2 SUPER CP) -> pick chars -> Stage Select
savestate.load(br_menu_tmp)
tap1("Start", 75)   -- Battle Royale
tap1("Down", 23)    -- 3P
tap1("Down", 23)    -- 4P
tap1("Start", 75)   -- ENTRY screen
tap1("A", 23)       -- 1P joins
tap2("A", 23)       -- 2P joins
tap1("Start", 85)   -- Character Select
tap1("A", 30)       -- 1P picks
tap2("Right", 18)   -- 2P moves 1 slot right
tap2("A", 85)       -- 2P picks -> Stage Select
if not confirm_stage_and_save(cfg.out_4p_2h, 4) then
  write_status(false, "Failed to generate build_4p_2h.state")
  client.exit()
  return
end

os.remove(br_menu_tmp)
write_status(true, "Generated all 3 builder savestates (diff=6 SUPER)")
client.exit()
