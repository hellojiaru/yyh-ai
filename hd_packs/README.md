# HD Mod Packs (`hd_packs/`)

This emulator ships with a **100% Procedural HD-2D GPU renderer** (zero copyrighted IP artwork included).
Users and community creators can optionally import external HD Mod Packs (`.zip` or folders) here via the Launcher's **HD Packs / 高清扩展包** manager.

## Standard Pack Structure

```text
hd_packs/<pack_id>/
├── pack.json          # Metadata (id, name, name_zh, version, priority, layers)
├── stages/            # Optional: stage_00_plane_a.png, stage_00_plane_b.png ... stage_14_plane_{a,b}.png (2048x1024)
├── portraits/         # Optional: portrait_01.png ... portrait_11.png (256x256 RGBA)
└── fighters/          # Optional: <name>_l4_atlas.png + <name>_l4_meta.bin (YL42 format, auto-discovered!)
```

Any layer omitted by a pack falls back seamlessly to the built-in Procedural HD-2D renderer.
Multiple packs can be enabled simultaneously (e.g. an L3 Stage+Portrait pack stacked with an L4 Fighter pack).
