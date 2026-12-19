# Specials, Ultimate Hit Arc & 8-Track Z80 Voice QA Checklist

Load this reference during **Phase 4 (Specials, Ultimate & FX)** and **Phase 5 (8-Track Z80 DPCM Voice Bank)**.

---

## 1. Available Skill Slots — Tactical Matrix & Acceptance Checkpoints (Enable Only What Fits!)

Slot names below are Character Studio API identifiers. You do **NOT** need all 7 slots enabled — enable only the moves that serve the fighter's core identity (often 3–5 focused moves; disable filler slots). Start with modular archetypes (`api.update_skills`) or upgrade signature moves to Skill-Forge 68000 scripts (`yyh-skill-forge`) when bespoke counter windows, hit-confirm chases, or multi-stage finishers are needed.

| Studio Skill Slot | Tactical Role | Key Acceptance Checkpoints |
| :--- | :--- | :--- |
| `rush_combo` | Mash / advancing rush combo | Entry distance, pushback between hits, whether light/fast/heavy derivations trigger as intended, whiff punish window |
| `ground_projectile` | Ground projectile / zoning | Spawn offset `(dx, dy)`, speed, lifetime, same-lane hit vs cross-lane miss, projectile clash or reflection interaction |
| `air_barrage` | Airborne multi-shot / barrage | Air execution window, trajectory & landing spot, near-ground cast stability, landing recovery |
| `sky_strike` | Targeted pillar / ground trap | Ground telegraph readability, pillar spawn position, active hit window, opponent walking out before impact |
| `blink_clones` | Mobility warp / counter stance | Warp or counter trigger conditions, stance-whiff cancel/recovery, corner behavior, cross-up facing flip & return to neutral |
| `fusion_heal` | Recovery / resource conversion | Heal amount, SP cost deduction, full-HP behavior, exact heal frame, interruptibility & consequence if struck mid-cast |
| `super_storm` | Ultimate Super (signature win-con) | Entry threshold (HP/SP), full multi-hit connection, climactic finisher, out-of-range whiff, guarded, cross-lane, early KO behavior |

### Command & Iteration Discipline
- For every move, document: **command motion + button, ground/air restriction, SP/HP cost, anim ID, hit range & effect, recovery, FX slot, and voice trigger frame**.
- Test **live joystick motions**, **facing-flip casts**, **adjacent command misfires**, and **jump/landing boundary frames** whenever ground & air share a motion (e.g., `236+B`).
- Keep a **known-good `.yyhchar` regression snapshot** before iterating on mechanics; re-run targeted scenarios after each parameter group changes, and always keep the delivered move list synced with final `cmd_motion` / `cmd_button` values.

---

## 2. Ultimate Super (`super_storm`) Full Hit-Arc Design & Audit

1. **Clear Readable Hit Arc (Optional Structure — Not a Rigid 5-Hit Quota)**:
   Whether your Ultimate is a single decisive strike, a counter burst, a steerable summon, or a multi-hit sequence, give it readable startup, clear hit/miss distinction, impactful payoff, and fair recovery.
   - Study vanilla supers for pacing, hitstop, knockback vector, finisher weight, and recovery — while authoring 100% original sprites, FX, voices, and script mechanics.
   - Whether multi-hit rush, counter burst, or charged single strike, emphasize impact at player-readable beats (brief shake/pause, audio cue, FX dissipation, opponent reaction).
   - Design clear **whiff**, **blocked**, and **interrupted** recovery states so opponents have a fair punish/reaction window.
2. **Full Frame-by-Frame Timeline Audit**:
   Record for every super test:
   - Startup frame, each individual damage frame & per-hit HP drop, P1/P2 X/Y displacement, defender hitstun state, HP/SP deltas (**confirm SP deducts only once**), key FX spawns, voice playback span, and exact frame control returns.
3. **Required Stress Matrix**:
   - **Spacing**: point-blank, mid-range, max tip range, and corner — confirm hit-1 pushback does **not** cause later hits to whiff!
   - **Branches**: left & right facing, guarded, cross-lane, early KO mid-sequence, plus **hit branch vs whiff branch** for hit-confirm supers.
   - **Threshold Gating**: test at **exact threshold** vs **1 point below threshold** for HP/SP gates, and verify the super motion never accidentally hijacks normal specials.
   - **VRAM / Coexistence**: test large bright ultimate FX simultaneously with an enemy projectile and battle HUD to catch VRAM tile overwrite, occlusion, flicker, or palette glitches.
   - **Dual-Super Exhibition Matches**: when demonstrating both fighters' ultimates in one continuous match, plan natural intro pacing and HP/SP conservation so both sides legitimately meet release conditions and finish cleanly to the result screen.

---

## 3. Verified 8-Track Z80 4-bit DPCM Voice Bank (`0x002E0000`)

Hardware spec (`character_studio/voice_bank.py`): **8000 Hz mono, 4-bit logarithmic DPCM, 32,768 bytes total (~32,736 bytes payload = ~8.18 seconds across all 8 slots)**.

| Slot | Key | Z80 Code | Purpose | Default Trigger | Suggested Duration |
|---:|---|---|---|---|---:|
| `0` | `kiai` | `0x06` | Normals / charge shout | Light/heavy attacks, charge | ~0.45s |
| `1` | `hurt` | `0x07` | Heavy hit / launch cry | Heavy hitstun / knockdown | ~0.55s |
| `2` | `proj` | `0x08` | Ground projectile (and shared air move) | `↓↘→ + B` (or custom) | ~1.05s |
| `3` | `sky` | `0x09` | Sky strike / pillar | `↓↓ + B` (or custom) | ~1.05s |
| `4` | `rush` | `0x0A` | Rush combo | Mash `A` / `B` (or custom) | ~1.10s |
| `5` | `blink` | `0x0B` | Blink / counter stance | `↓↘→ + A` (or custom) | ~1.05s |
| `6` | `super` | `0x0C` | ★ Ultimate Super shout | `→↓↘ + A` (or custom) | ~1.45s |
| `7` | `heal` | `0x0D` | Heal / recovery | `↓↓ + A` (or custom) | ~1.00s |

### Voice Casting & Post-DPCM Engineering Rules
1. **Audition the 2 hardest lines first**: `1 hurt` (must sound like breath cut short by impact) and `6 super` (must stay crisp and legible over music and hit SFX). Confirm language, vocal persona, energy, and clip length with the player before producing all 8 slots.
2. **Track a Voice Sheet**: for each slot, record line/vocal direction, source asset & license, version, assigned moves (if shared across ground+air, verify semantics & rhythm for each move), trigger keyframe, and audition verdict.
3. **Judge ONLY after 8 kHz DPCM encoding & in-game mixing**:
   - Trim leading/trailing silence, tame plosives (`p/b/t`) and harsh sibilance (`s/sh`), normalize gain, then compare both the Studio DPCM preview (`/audio.wav?mode=dpcm`) AND a real-match recording with BGM + combat SFX.
   - Long phrases, distant mic takes, and heavy breathing waste the 8.18s budget and turn muddy at 8 kHz; favor sharp attack transients, clear accented syllables, and short clean tails.
   - Compare candidate takes against the **exact same battle clip** to isolate acting vs encoding vs mix issues.
   - If the Agent cannot listen to audio directly, provide A/B comparison recordings for the player, paired with waveform plots and Z80 frame logs verifying onset, cutoff, and duration.
4. **Dual-Fighter Voice Preemption Audit (Critical Real-Hardware Trap)**:
   - Confirm all 8 slots trigger individually **and** under chaotic dual-fighter combat (simultaneous casts, trades, hit/hurt overlaps, vanilla SFX).
   - **Common failure mode**: a multi-hit super emits its Z80 voice command on startup, but a rapid follow-up hit/hurt SFX overwrites Z80 playback milliseconds later, muting the shout!
   - **Fix**: cross-reference frame-by-frame Z80 trigger logs with the raw game audio track; move `play_voice` to a safe keyframe or short gap (e.g., landing cleanly across the climactic finisher, and never on the same `on_enter` frame as `spawn_fx_burst`). **Re-run this check after every animation, FX, or audio edit.**
