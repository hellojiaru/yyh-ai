---
name: yyh-hd-pack-creator
description: >-
  End-to-end zero-ROM-asset playbook to create, remix, calibrate, and OpenGL-3.3-verify L4 cel-anime
  HD Packs (.yyhpack) for BOTH all 11 Vanilla Fighters and ANY Custom .yyhchar Fighter (plus 8
  dual-plane stages & 256x256 portraits) in Yu Yu Hakusho: Makyou Toitsusen using YYH HD Pack Studio
  (port 19960, v1.1+). Covers 4x4 reference grid export, Sheet-1 character-locked cel-anime art
  generation, ref-guided white-clothing-safe smart sheet slicing, batch scale calibration, 1-click
  2P-4P alt color skin derivation, 85+/100 Quality Audit, live yyh_hd.dll stacked combat screenshot
  verification, and Full or Lightweight Incremental Patch .yyhpack export.
---

# YYH HD Pack Creator (`hd_studio` v1.1+) — End-to-End Playbook

Use this skill whenever asked to:
- Author a brand-new L4 HD Pack for a **Custom `.yyhchar` Fighter** (e.g., `azure_fang` or any community original fighter),
- Remaster or build a custom skin for any of the **11 Vanilla Fighters** (1P–4P),
- **Import & remix** an existing HD Pack and export a **Lightweight Incremental Patch `.yyhpack`**,
- Create or polish **2048×1024 dual-plane HD stages** (`Plane B` + `Plane A`) or **256×256 HD battle portraits** (portrait-only packs do NOT require full fighter frame coverage).

> **Zero-Copyright & Clean-Repo Law (NEVER Violate)**
> - **NEVER** modify any `.md` ROM file on disk.
> - **NEVER** bundle raw ROM reference grids inside an exported `.yyhpack` archive.
> - Keep working projects in `hd_studio/projects/` (gitignored), temporary grids in scratch folders, and installed packs in `hd_packs/` (gitignored).

---

## 1. Connecting to YYH HD Pack Studio (`19960`)

HD Pack Studio runs independently from Character Studio (`19940`) on default port **`19960`**:

```python
from hd_studio.studio_client import HDStudioClient

api = HDStudioClient("http://127.0.0.1:19960")
cat = api.catalog()
print("ROM OK:", cat["rom_status"]["ok"])
print("Custom fighters:", [c["mod_id"] for c in cat["custom_fighters"]])
print("Installed HD packs:", [p["id"] for p in cat["installed_hd_packs"]])
```

If port `19960` is not running yet, start `python -m hd_studio.run_hd_studio --port 19960 --no-browser` (or `启动_高清工坊.bat`).

### Fighter Key Conventions (`fighter_key`)
| Target | `fighter_key` | Compiled Path inside `.yyhpack` |
| :--- | :--- | :--- |
| Vanilla 1P | `yusuke`, `hiei`, `kurama`, `kuwabara`, `genkai`, `sensui`, `jin`, `itsuki`, `elder_toguro`, `chu`, `toguro` | `fighters/<slug>_l4_{atlas.png,meta.bin}` + `portraits/portrait_XX.png` |
| Vanilla 2P–4P | `yusuke_p2`, `hiei_p3`, `toguro_p4` | `fighters/<slug>_p2_l4_{atlas.png,meta.bin}` |
| Custom `.yyhchar` 1P | `custom:<mod_id>` (e.g. `custom:kof_terry`) | `custom_fighters/<mod_id>/l4_{atlas.png,meta.bin}` + `portrait.png` |
| Custom `.yyhchar` 2P–4P | `custom:<mod_id>:p2` (or `:p3`, `:p4`) | `custom_fighters/<mod_id>/p2_l4_{atlas.png,meta.bin}` |

---

## 2. Workflow A — Full Custom `.yyhchar` Fighter L4 HD Pack (e.g. `kof_terry`)

### Step 1: Create Project & Export Numbered `4×4` Reference Grids
```python
api.create_project(
    "kof_terry_hd",
    name_zh="特瑞 · L4 赛璐璐高清包",
    name_en="Terry Bogard L4 HD Pack",
    priority=150,
    init_custom_fighters=["kof_terry"],
    overwrite=True,
)
grids = api.export_ref_grids(
    "kof_terry_hd", "custom:kof_terry",
    out_dir="scratch/terry_grids",
    cols=4, rows=4, cell_size=256, include_labels=True,
)
# Outputs: sheet_01_ref.png .. sheet_0N_ref.png, portrait_ref_256.png, grids_manifest.json
```

### Step 2: Generate Character-Locked 1990s Cel-Anime Art (Anti-Drift Golden Rule!)
1. **Match the 1994 Yu Yu Hakusho OVA / Studio Pierrot cel-anime house style** so the custom fighter blends seamlessly with `yyh_hd_complete_v2`:
   - Crisp hand-inked dark outlines (black/very dark ink), **flat 2-tone hard cel shadows** (no blurry airbrushed 3D gradients, no plastic gloss), warm anime skin tones, pure white `#FFFFFF` studio background, ZERO text/grid labels inside the generated artwork.
2. **Generate Portrait + Sheet 1 FIRST**:
   - Feed `portrait_ref_256.png` → generate a sharp 256×256 anime battle portrait (facing right, classic 1990s bust framing).
   - Feed `sheet_01_ref.png` (plus an optional style sample crop from an installed vanilla HD fighter) → generate `sheet_01_hd.png` (clean 4×4 grid on pure `#FFFFFF` white background, strict pose-for-pose alignment to all 16 cells).
   - Visually inspect `sheet_01_hd.png` with `read_file` BEFORE proceeding!
3. **Lock Sheets 2..N to Sheet 1** (in parallel):
   - Pass BOTH `sheet_0K_ref.png` (pose guide) AND the approved `sheet_01_hd.png` (character design & line-weight anchor) so costume details, face proportions, and ink thickness remain 100% consistent across all 80–115 poses!

### Step 3: One-Call Smart Sheet Slicing & White-Clothing-Safe Import
Use `api.import_sprite_sheet(...)` — it automatically slices the `4×4` sheet, trims faint residual grid lines (`edge_inset=6`), runs **reference-guided white-clothing-safe background keying** (`use_ref_key=True`, keeping white shirts/caps/stars 100% solid while punching real enclosed background holes), de-fringes to `0.0%` white halo, and 1:1 auto-calibrates every pose's feet & center:

```python
for i in range(grids["sheet_count"]):
    rep = api.import_sprite_sheet(
        "kof_terry_hd", "custom:kof_terry",
        sheet_path=f"scratch/terry_hd_sheet_{i+1:02d}.png",
        sheet_index=i, cols=4, rows=4,
        edge_inset=6, strip_bg="auto", use_ref_key=True,
        defringe=True, auto_calibrate=True,
    )
    print(f"Sheet {i+1}: {rep['imported_count']} poses, avg_fringe={rep['avg_white_fringe_pct']}%")

api.import_portrait("kof_terry_hd", "custom:kof_terry", "scratch/terry_portrait_hd.png")
```

### Step 4: Mandatory Vanilla Geometry Alignment Gate (Separate From Total Score!) & 1-Click 2P–4P Alt Skins
**NEVER rely solely on pack `score >= 85` as proof of geometry alignment!** `GET /api/v1/projects/{pid}/audit` now separates `score` from the independent `geometry_audit` block (and fails `geometry_audit` whenever `checked_poses == 0` on fighter-frame targets, while treating `portrait_only` packs as `not_applicable`). Independent per-pose redraws or detached floating FX sparks can make the character jump larger & smaller frame-to-frame in real combat. Always run the native MD bbox alignment gate:
```python
# 1. One-click lock every pose's draw_w/draw_h/off_x/off_y to native 1994 MD bbox
#    (uses main-body connected component when detached FX sparks exist so sparks NEVER shrink the torso!)
api.align_vanilla_geometry("kof_terry_hd", "custom:kof_terry", preserve_detached_fx_body=True)

# 2. Verify every pose's height/center/foot deviation is within <= 4.0 native MD pixels
geom = api.geometry_audit("kof_terry_hd", "custom:kof_terry", max_px_err=4.0)
assert geom["ok"], f"Geometry drift poses: {geom['outliers'][:5]}"

# Optional: globally scale entire fighter by e.g. 0.96x or adjust ground baseline dy in <10ms
api.batch_transform("kof_terry_hd", "custom:kof_terry", scale_mul=1.0, dx=0.0, dy=0.0)

# Optional: 1-click derive 2P/3P/4P alt color skin (protects black ink, white clothes, skin & blonde hair!)
# Presets: kof_blue, shadow_purple, emerald_jade, crimson_gold, midnight_noir, golden_aura, custom_hue
api.generate_alt_skin("kof_terry_hd", "custom:kof_terry", target_color_slot=1, preset="kof_blue")
```

---

## 3. Workflow B — Remixing an Existing HD Pack → Lightweight Incremental Patch

```python
api.import_pack(source_pack_id="yyh_hd_complete_v2", new_project_id="yusuke_polish", overwrite=True)
api.import_pose_hd("yusuke_polish", "yusuke", "pose_001", "path/to/new_idle.png", strip_bg="auto")
# Export ONLY modified frames as a tiny (~50-200 KB) high-priority patch pack!
api.export_yyhpack("yusuke_polish", "character_studio/exports/yusuke_polish_patch.yyhpack", mode="patch")
api.install_to_launcher("yusuke_polish", mode="patch", enable=True)
```

---

## 4. Mandatory Quality Gate & Live OpenGL 3.3 Verification

NEVER ship a pack without passing ALL THREE gates:

1. **5-Dimension Quality Audit (`score >= 85`, target `100/100 S`, `hard_errors == []`)**:
   ```python
   audit = api.audit("kof_terry_hd")
   assert audit["ok"] and audit["score"] >= 85 and not audit["hard_errors"]
   ```
2. **Visual Contact Sheet Inspection**:
   ```python
   api.render_contact_sheet("kof_terry_hd", "custom:kof_terry", "scratch/contact_sheet.png", cols=10)
   # Inspect scratch/contact_sheet.png via read_file! Confirm 0 white halos, 0 clipped limbs, solid whites.
   ```
3. **Real OpenGL 3.3 `yyh_hd.dll` Live Combat Verification (Stacked on Base Packs)**:
   - `api.playtest(...)` automatically stacks enabled Launcher base packs (e.g., `yyh_hd_complete_v2`) underneath your pack AND automatically waits past the ~295-frame `"始め"` round intro for combat action presets (`attack`, `special_a`, `special_b`, `special_dd_b`)!
   ```python
   for act, opp, stg in [("idle", "yusuke", 0), ("special_b", "yusuke", 0), ("special_dd_b", "hiei", 14)]:
       res = api.playtest(
           "kof_terry_hd",
           fighter_key="custom:kof_terry",
           opponent_slug=opp,
           stage_id=stg,
           action_preset=act,
           inspector=True,
           headless_shot_out=f"scratch/verify_{act}.png",
       )
       assert res["ok"] and res["verify"]["l4_hits"][0] is True
   # Inspect verify_*.png via read_file to confirm L4:HIT, proportions, shadows & style match!
   ```

### Export, Security Check & Launcher Install
```python
from scripts.mod_subscriptions import inspect_local_mod_archive

out = "character_studio/exports/kof_terry_hd.yyhpack"
api.export_yyhpack("kof_terry_hd", out, mode="full")
kind, _ = inspect_local_mod_archive(out)
assert kind == "hd_pack"
api.install_to_launcher("kof_terry_hd", mode="full", enable=True)
```
In-game live hotkeys: `F7` toggle L4 · **`Ctrl+F7` hot-reload packs** · **`Ctrl+F8` toggle HD Inspector HUD** · `F12` lossless screenshot.
