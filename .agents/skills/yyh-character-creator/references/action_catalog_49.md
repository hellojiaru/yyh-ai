# 49-Action Catalog, Movement Feel & HUD Verification Checklist

Load this reference during **Phase 3 (Sprite Coverage, Normalization & Hitboxes)** and **Phase 6 (Scenario Matrix Verification)**. Always verify current IDs against `GET /api/v1/meta` (`character_studio/treasure_tables.py -> ANIM_CATALOG`) in case Studio upgrades.

---

## 1. Template Inventory Accounting

Do not confuse these four distinct numbers:
- **117 base meta-sprite slots**: Every used slot must map to original character frames; add expansion slots only if bespoke skills require them.
- **192 animation table entries**: Includes reuses and derivations across states.
- **181 hitbox table entries**: Pushbox, 3-band hurtboxes, attack boxes, and guard boxes.
- **49 named real-hardware catalog actions**: Listed below. Multiple actions may share frames, but **each action's entry/exit timing, draw offsets (`dx`/`dy`), and hitboxes must still be checked individually**.

---

## 2. Complete 49-Action Catalog Table

| Category | Verified Animation IDs (`ANIM_CATALOG`) |
| :--- | :--- |
| **Basic Stances (6)** | `0` Stand Idle · `5` Forward/Back Walk · `3` Stand Turn · `1` Crouch In · `2` Crouch Idle · `4` Crouch Turn |
| **Guard & Dash (4)** | `9` Stand Guard · `10` Crouch Guard · `11` Forward Dash · `12` Backdash |
| **Jump & Lane (6)** | `13` Pre-Jump · `8` Neutral Jump · `6` Forward Jump Roll · `7` Back Jump Roll · `14` Landing · `15` Lane Switch |
| **Charge & Cinematics (3)** | `19` Spirit Charge · `17` Round Intro · `20` Taunt / Victory |
| **Ground Normals (6)** | `128` 5B Stand Light · `130` 5A Stand Heavy · `129` Close Multi-Hit 5A · `131` 6A Forward Heavy · `132` 2B Crouch Light · `134` 2A Crouch Sweep |
| **Air Normals & Throw (4)** | `144` jB Air Light · `149` jA Air Heavy · `148` Diagonal Air Kick · `184` Close Throw |
| **Specials & Derivations (9)** | `160` Rush Light · `161` Rush Fast · `162` Combo Heavy Follow-up · `164` Ground Projectile · `172` Air Barrage · `166` Sky Strike · `165` Blink / Tactical · `167` Heal / Recovery · `170` Ultimate Super |
| **Hit Reactions & States (11)** | `32` Stand Light Hit · `33` Stand Heavy Hit · `34` Crouch Hit · `44` Stand Blockstun · `45` Crouch Blockstun · `36` Air Launch Tumble · `40` Knockdown Bounce · `41` Knockdown Flat · `42` Wakeup · `43` Combo Stagger · `18` Dizzy |

### Recommended Action Coverage Log Format

Record each of the 49 IDs in a structured table so nothing is silently skipped:

```text
Action ID | Trigger Input or State | Facing / Lane | Observed Behavior & Hitbox Fit | Screenshot / Timestamp | Reachability (Live vs Isolated)
```

### Live-Triggered vs Isolated Playback Rule
- In real two-character original showcases (e.g., Cen Xian & Lu Zhao), ~42 of the 49 actions are naturally triggered by standard inputs or combat states, while **7 actions (`17, 18, 36, 43, 129, 161, 162`)** often require dedicated setups or isolated animation playback.
- **Honesty Rule**: Isolated playback proves only that the animation renders cleanly without corruption; it does **not** prove live gameplay reachability. Either test live reachability separately or explicitly mark intentionally unused/disabled derivations in the checklist.

---

## 3. High-Risk Gameplay & Visual Spot Checks

1. **In-Motion Mechanics & Silhouette Integrity**:
   - Check breathing in idle (`#0`), alternating weight transfer in walk/run (`#5`, `#11`) against actual `walk_speed` to eliminate foot sliding, crouch-stretch timing in jumps (`#13 → #8/#6/#7 → #14`), and turnaround/guard recovery (`#3/#4/#9/#10`).
   - Keep head-to-body ratio, hairstyle, garment folds, weapon length, and grip position consistent against the locked model sheet.
   - Inspect wide punches, weapon swings, and knockdown frames (`#130`, `#131`, `#134`, `#40`, `#41`) at native `112×112` resolution for canvas edge clipping, stray fringe pixels, or color banding.
2. **Manual Hitbox Polish After `autofit_hitboxes`**:
   - Spot-check all 181 entries focusing on frames with non-zero animation `dx`/`dy` offsets, facing flips, airborne poses, low/crouching hurtboxes, and max-extension strikes.
   - Ensure visual feedback and hitstun clearly distinguish light vs heavy, stand vs crouch, ground vs air, and hit vs guarded states.
   - Align active attack boxes strictly with the striking limb/weapon on active frames, and verify FX visuals match actual collision range.
3. **Lane Switch (`#15`) Audit**:
   - Test **front → back** and **back → front**, **left and right facing**, and **near both corners**.
   - Verify landing position, post-hop facing, front/back lane collision separation, and exact frame player regains control.
4. **Throw (`#184`) Audit**:
   - Test BOTH **point-blank grab** AND **just-out-of-range whiff**, from **both left and right sides**.
   - Verify grab condition, mutual snap alignment of attacker/defender, release point, damage frame, knockdown, wakeup, and clean return to neutral controllable state.
5. **HUD, Nameplate & Dual-Custom Same-Screen Check**:
   - Verify the original `32×32` portrait and `32×16` nameplate on character select, battle HUD, and across P1/P2 slots.
   - Test HP & SP bars at **full, draining, low-HP (Red-HP)**, and with **two custom fighters on screen simultaneously**.
   - **Runtime HUD Palette Trap**: Confirm the target launcher renders the SP bar in its intended cyan/blue tone rather than matching warm HP tones due to shared runtime CRAM overwrite. Never assume a video-recording RAM palette fix applies to the default launcher without verifying the actual release entry point.
