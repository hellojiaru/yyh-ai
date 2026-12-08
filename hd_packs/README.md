# HD Mod Packs (`hd_packs/`)

This emulator ships with a **100% Procedural HD-2D GPU renderer** (zero copyrighted IP artwork included).
Users and community creators can author, remix, and import external HD Mod Packs (`.yyhpack` / `.zip` or folders) using **YYH HD Pack Studio (`启动_高清工坊.bat`)** and the Launcher's **Mods Hub / 扩展中心**.

## Standard Pack Structure

```text
hd_packs/<pack_id>/
├── pack.json                         # Metadata (id, name, name_zh, version, priority, layers, export_mode)
├── stages/                           # Optional: stage_00_plane_b.png (2048x1024 RGB) & stage_00_plane_a.png (RGBA)
│                                     #           Independent per-plane override across stacked packs!
├── portraits/                        # Optional: portrait_01.png ... portrait_11.png (256x256 RGBA)
├── fighters/                         # Optional: <slug>[_p2|_p3|_p4]_l4_atlas.png + _l4_meta.bin (YL42 format)
│                                     #           Supports pose-level incremental patch merging across stacked packs!
└── custom_fighters/                  # Optional: Independent HD art for ANY custom `.yyhchar` fighter!
    └── <mod_id>/                     # Dynamically bound regardless of which ROM slot the mod mounts into!
        ├── l4_atlas.png              # 1P L4 HD atlas (plus optional p2_/p3_/p4_l4_atlas.png alt skins)
        ├── l4_meta.bin               # YL42 pose table
        └── portrait.png              # 256x256 RGBA HD battle portrait
```

- Any layer omitted by a pack falls back seamlessly to lower-priority packs or the built-in Procedural HD-2D renderer.
- **Pose-Level Patch Stacking**: High-priority patch packs containing only modified poses merge cleanly on top of full base packs without duplicating unmodified frames!
- **Creator Live Hotkeys (`yyh_hd.dll`)**: `F7` toggle L4 · `Ctrl+F7` hot-reload all HD packs · `Ctrl+F8` toggle HD Frame Inspector HUD · `F12` lossless screenshot.
