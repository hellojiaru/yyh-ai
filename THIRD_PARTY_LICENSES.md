# Third-Party Licenses & Notices

The portable Windows release package (`YYH-AI-v3.0.0-Windows-x64.zip`) bundles trimmed official redistributables and open-source native libraries from the following projects:

## 1. Genesis Plus GX (Non-Commercial Open-Source License)
- Upstream project: https://github.com/ekeeke/Genesis-Plus-GX (libretro mirror: https://github.com/libretro/Genesis-Plus-GX, commit `51348f65738b0c75f4b8b4488fbc67645e3769af`)
- Bundled core DLL: `hd_client/bin/genesis_plus_gx_hd.dll` (built from unmodified upstream Genesis Plus GX linked with the read-only VDP/RAM export hook `hd_client/core_hook/yyh_vdp_export.c`; full hook source and build script `hd_client/build_core.py` are published in this repository).
- [Corresponding upstream source archive for v3.0.0](https://github.com/hellojiaru/yyh-ai/releases/download/v3.0.0/Genesis-Plus-GX-51348f6-source.zip). The project source archive from the same release contains the VDP hook and build script.
- Copyright & License Notice:
  - Copyright (c) 1998-2003 Charles MacDonald
  - Copyright (c) 2007-2026 Eke-Eke
  - Some portions copyright Nicola Salmoria and the MAME team
  - All rights reserved.
  - Redistribution and use of this code or any derivative works are permitted provided that:
    1. Redistributions may not be sold, nor may they be used in a commercial product or activity.
    2. Redistributions that are modified from the original source must include the complete source code, including the source code for all components used by a binary built from the modified sources.
    3. Redistributions must reproduce the above copyright notice, this list of conditions and the following disclaimer in the documentation and/or other materials provided with the distribution.
  - THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE DISCLAIMED.
- Includes Nuked OPN2 core (Copyright (C) 2017-2022 Alexey Khokholov / Nuke.YKT, LGPL-2.1-or-later) and Tremor (Copyright (c) 2002 Xiph.org Foundation, BSD-style).

## 2. Simple DirectMedia Layer 2 (SDL2 — zlib License)
- Project: https://www.libsdl.org/
- Bundled binary: `hd_client/bin/SDL2.dll` (unmodified official SDL2 Windows x64 runtime).
- License: zlib License (Copyright (C) 1997-2025 Sam Lantinga).

## 3. stb Single-File Libraries (`stb_image`, `stb_truetype`, `stb_image_write` — MIT / Public Domain)
- Project: https://github.com/nothings/stb
- Statically linked into `hd_client/bin/yyh_hd.dll` for PNG texture loading, TrueType HUD font rendering, and screenshot capture.
- License: Dual-licensed under MIT License and Public Domain (Unlicense), Copyright (c) 2017 Sean Barrett.

## 4. BizHawk 2.11.1 (MIT License)
- Project: https://github.com/TASEmulators/BizHawk
- Bundled core: Genesis Plus GX (`gpgx.wbx.zst`) for classic fallback Sega Mega Drive / Genesis emulation.
- License: MIT License (Copyright (c) 2011-2026 BizHawk Team).

## 5. ONNX Runtime (MIT License)
- Project: https://github.com/microsoft/onnxruntime
- Used for pure-CPU neural network inference (`CPUExecutionProvider`).
- License: MIT License (Copyright (c) Microsoft Corporation).

## 6. Python 3.12 Embeddable Distribution & Tkinter (PSF License 2.0)
- Project: https://www.python.org/
- Official Python Software Foundation signed Windows x64 embeddable binaries (`runtime/python.exe`, `runtime/pythonw.exe`).
- License: Python Software Foundation License Version 2.

## 7. NumPy (BSD 3-Clause License)
- Project: https://numpy.org/
- License: BSD 3-Clause License (Copyright (c) 2005-2026 NumPy Developers).

## 8. Pillow / PIL (HPND / MIT-CMU License)
- Project: https://python-pillow.org/
- Used locally by `character_studio/`, `hd_studio/`, `stage_studio/`, and `scripts/vanilla_rom_assets.py` for sprite/portrait/stage PNG decoding and runtime `.yyhchar` / `.yyhstage` / `.yyhpack` processing.
- License: Historical Permission Notice and Disclaimer (MIT-CMU), Copyright (c) 1997-2011 Secret Labs AB, Copyright (c) 1995-2011 Fredrik Lundh, Copyright (c) 2010-2026 Jeffrey A. Clark and contributors.

## 9. Electron 35 (MIT License & Chromium Open-Source Licenses)
- Project: https://www.electronjs.org/
- Bundled binary: `electron_client/node_modules/electron/dist/electron.exe` and its official Chromium/V8 support DLLs (unmodified official signed Electron Windows x64 runtime; full Chromium third-party license text is bundled in `electron_client/node_modules/electron/dist/LICENSES.chromium.html`).
- License: MIT License (Copyright (c) Electron contributors & GitHub Inc.).

## 10. Open-Source Room Name Filter Wordlists (MIT License)
- Bundled in `online_server/wordlists/` (`cn_sensitive_mit.txt` from `konsheng/Sensitive-lexicon` and `en_profanity_mit.txt` from `snguyenthanh/better_profanity`; see `online_server/wordlists/THIRD_PARTY_LICENSES.txt`).
- License: MIT License.

## Copyright & Trademarks Disclaimer
*Yu Yu Hakusho: Makyou Toitsusen* (幽游白书：魔强统一战, 1994) and all associated characters, art, and audio are the intellectual property of Treasure Co., Ltd., SEGA Corporation, Yoshihiro Togashi, Shueisha, Fuji TV, and Studio Pierrot. This project is an independent, non-commercial AI research and fan gameplay tool and is not affiliated with or endorsed by any rights holder. **Zero ROM files, savestates, or third-party IP derivative art packs are included in this repository or its releases.**
