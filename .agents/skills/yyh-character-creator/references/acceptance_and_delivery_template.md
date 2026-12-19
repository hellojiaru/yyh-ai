# 4-Stage Acceptance, Evidence Logging & Delivery Template

Load this reference during **Phase 6 (Acceptance, Installation & Delivery)** or whenever assembling a review report for a community `.yyhchar` character.

---

## 1. Four-Stage Quantitative & Real-Hardware Acceptance Gate

| Stage | Required Actions | Required Evidence Artifacts |
| :--- | :--- | :--- |
| **1. Static Studio Gate** | Check all 117 slot bindings, zero leftover template frames, 4P palettes, VDP tile budgets (`<=56t` rec / `<=4096t` bank). Run `quality-audit` (recommended `>=85`, `0` hard errors), `validate` (`0` errors), `lint_skills` (`0` errors), and `verify-mod` (`zero_rom_modified_on_disk: true`). | Studio audit/validate/linter reports, full `contact_sheet.png`, and hitbox-overlaid animation strips (`#0, #6, #19, #128, #130, #160, #164, #170`). |
| **2. Clean-Savestate Scenario Matrix** | Reload a clean savestate before every test (`run_bizhawk_test` or pure-RAM `native_libretro`). Test movement, guard, walk-and-throw (`#5` → `#184`), lane switch (`#15`), hit reactions, all **enabled** specials (plus prerequisite/control branches), and voice tracks across L/R facing, front/back lanes, corners, spacing, hit & failure branches. If runtime cannot execute, NEVER claim `ok=True`. | 49-action coverage table, per-move HP/SP & damage frames, earliest guardable/actionable frame, key displacements, Z80 DPCM logs (when BizHawk runs), and real MD screenshots. Explicitly tag any isolated-playback or inconclusive entries. |
| **3. Continuous Intro-to-Results Duel & Player Playtest** | Record a match or let the player playtest in the target environment. Verify HUD/SP bar colors, enabled specials, voice/FX coexistence, and post-match stability; collect player feedback for Round-2 refinement (keep snapshots for 1-click rollback). | Video or playtest notes + before/after frame comparison. Log exact ROM version/CRC32, test scenario, character revision, and `.yyhchar` SHA-256 hash. |
| **4. Separated Export / Playtest Install / Activation** | Export `.yyhchar` via Studio API; install for playtest (`activate=False`) with exact matching SHA-256; activate (`activate=True`) ONLY when the player confirms. Confirm license rights for every original/third-party asset before public sharing. | Final `.yyhchar` package, updated enabled-move command sheet, honest 5-dimension acceptance summary, and explicit list of **untested routes & known limitations**. |

---

## 2. Review Priority Order

Evaluate finished characters in three layers:
1. **Asset & Action Completeness** — zero template residue, intact 117-slot coverage, consistent proportions, readable HUD, valid tile/voice budgets.
2. **Mechanical Correctness** — every normal, lane switch, walk-and-throw (`#5`→`#184`), enabled specials, ultimate hit-arc, and voice tracks behave as designed across hit/whiff/block/corner/cross-lane branches.
3. **Play Feel & Polish** — rhythm, responsiveness, audio mix clarity, and visual impact. Note that high audit scores, dual-super showcase hits, and 8-track playback validate build readiness; long-term matchup balance across the full roster and subjective voice taste still benefit from human playtesting.

---

## 3. Graceful-Degradation Partial Delivery Template

Whenever the environment lacks a plugin, image/voice generator, audio-listening tool, or emulator, complete all reachable stages using player-supplied assets and report honestly using this template:

```markdown
### Delivery Summary — <Character Name> (`<project_id>` v<version>)
- **Package**: `<path>.yyhchar` (SHA-256: `<hash>`)
- **Official ROM Verified**: `<CRC32 / region>` (0 bytes modified on disk)
- **Completed Gates**:
  - [x] Static Studio Gate: Quality Audit `<score>/100 (<grade>)`, Validate `0 errors`, Linter `0 errors`
  - [x] Visual Inspection: Contact sheet + boxed animation strips reviewed
  - [ ] / [x] Clean-Savestate Scenario Matrix: `<N>/49` live-triggered, `<M>/49` isolated-playback, `<K>` intentionally unused
  - [ ] / [x] Continuous Intro-to-Results Duel + Raw Audio Track: `<video path or reason skipped>`
  - [ ] / [x] Target Launcher Reload Verification: `<verified / not requested / blocked>`
- **Enabled-Move Command Sheet**: (sync with final `cmd_motion` + `cmd_button` + SP/HP gates; list disabled slots honestly)
- **Explicit Gaps / Untested Paths / Known Limits**:
  - e.g., Audio audition pending human review of attached DPCM comparison clips
  - e.g., Matchup testing limited to `<opponents>`; full 11-fighter roster balance untested
```

---

## 4. Non-Prescriptive Case-Study Reference (Cen Xian & Lu Zhao)

These two original co-created characters (archived in `showcase/original_character_review/`) illustrate how distinct fighting identities map cleanly onto the 7 Studio slots — treat all stats, languages, and tool choices purely as examples:

| Aspect | Example A: 岑弦 (Cen Xian) | Example B: 芦照 (Lu Zhao) |
| :--- | :--- | :--- |
| **1-Sentence Identity** | Close-range offset pressure & point-blank multi-pulse burst | Defensive counter-stance & mid-range tidal pillar control |
| **Signature Tactical Split** | `rush_combo` 2-hit advancing dash · `blink_clones` short phase-shift · `super_storm` close 4-hit shockwave launch (90 dmg tested) | `rush_combo` elbow-into-low-kick · `blink_clones` defensive guard counter · `super_storm` 3-stage tidal counter finisher (87 dmg tested) |
| **Real Hardware Lessons Caught** | Multi-hit super initially had its Z80 shout preempted by follow-up hit SFX → fixed by shifting `play_voice` to land cleanly across the final shockwave | Dual-custom same-screen check revealed runtime shared CRAM warm override turning cyan SP bar same color as HP bar → always verify target launcher HUD palette |
