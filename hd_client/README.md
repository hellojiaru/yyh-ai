# `hd_client` — Procedural HD-2D, 4P Multi-Seat & In-RAM Mod Engine (OpenGL 3.3 · Pure-DLL)

[English](#english) · [简体中文](#简体中文)

---

## 简体中文

`hd_client` 是 `yyh-ai v2.1.0` 内置的 **零素材程序化 HD-2D + 4P 多席位联机 + 模块化扩展与内存软补丁引擎**（纯 C11 + OpenGL 3.3 + SDL2）。它以 **纯 Win64 DLL（`yyh_hd.dll` + `genesis_plus_gx_hd.dll`，全包零自定义 `.exe`）** 形式运行在官方 PSF 签名的 `runtime/pythonw.exe` 独立子进程中：

- **100% 版权合规 · 零预置 IP 衍生素材**：本体不包含任何版权角色立绘、重绘舞台或角色精灵图。默认内置**纯实时 GPU 程序化高清管线**，所有画面完全从用户合法加载的本地 ROM 与实时 VDP 硬件层即时渲染（单帧约 `1.09 ms` / GPU `0.74 ms`）：
  - **实时反抖动 `xBRZ-4x` 双层舞台着色器**：基于只读 VDP 硬件快照（[`core_hook/yyh_vdp_export.c`](core_hook/yyh_vdp_export.c)）实时重建 Plane A / Plane B 视差背景，自动消除 16-bit 棋盘/竖条抖动并平滑曲线边缘；
  - **2-Pass 赛璐珞动画风实时人物增强 (`F6`)**：5×5 去抖动 `xBRZ-4x` 曲线矢量拟合 + `Anime4K` 线条收细与 1.1px 描边/轮廓光，可按 `F6` 随时切回锐利像素人物；
  - **全模式程序化矢量 HUD + 实时 ROM 解码 4× 头像**：完整覆盖 `1v1`、`2v2`、`1v3` 与 **`4人混战 (FFA)`** 四席位血条栏、Mod 中文/英文名牌、阵亡灰化、红血满气超必杀闪烁提示、多席位独立 AI 版本徽章（`V2.7S/A/B/C` / `V1.5` / `V1.6`）、地面锁定柔和阴影与自适应 HDR 灵气泛光。
- **原生 SEGA Team Player 4P 分线器与双键盘/4手柄物理隔离**：支持单机最多 4 名人类玩家或最多 4 个独立神经网络 AI 任意混搭对战，并支持四席位 0 偏移 `.yyhrep.gz` 高清录像回放。
- **模块化外部高清包 (`hd_packs/`) 与角色 Mod 纯内存软补丁 (`.yyhpatch`)**：
  - 自动按优先级叠加用户导入的 L3 舞台/头像包与 L4 高清角色图集包，缺失资源层无缝回退至内置程序化 HD-2D；
  - 接收由官方原版 ROM 与 `.yyhchar` 动态生成的临时 `.yyhpatch` 差分补丁，仅在易失性 ROM 内存中热应用（硬盘原版 ROM 始终只读、零修改）。
- **实时快捷键**：`F1` 切换 `高清 HD-2D` / `Sony PVM CRT` / `1994 原版像素` · `F2` 泛光 · `F3` 阴影 · `F4` 高清 HUD · `F5` 秒重开 · `F6` 赛璐珞/像素人物 · `F7` 开关已导入的 L4 角色包 · `F9` 随机换将 · `F10` 实时 68000 硬件判定框调试 · `F11` 暂停/接管 AI · `F12` 无损截图 · `Alt+Enter` 全屏。

### 从源码复现编译（Windows x64 + MSVC 2022）

1. 安装 **Visual Studio 2022 Build Tools**（勾选 *Desktop development with C++* / Windows SDK）与 Python 3.12。
2. 克隆未改动的上游 Genesis Plus GX（锁定验证提交 `51348f65`）：
   ```powershell
   git clone https://github.com/libretro/Genesis-Plus-GX.git hd_client/third_party/Genesis-Plus-GX
   git -C hd_client/third_party/Genesis-Plus-GX checkout 51348f65738b0c75f4b8b4488fbc67645e3769af
   ```
3. 一键编译核心 DLL 与高清客户端 DLL：
   ```powershell
   python hd_client/build_core.py    # 输出 hd_client/bin/genesis_plus_gx_hd.dll
   python hd_client/build_client.py  # 输出 hd_client/bin/yyh_hd.dll
   ```
4. 将官方 `SDL2.dll`（可取自 `emulator/dll/SDL2.dll`）放入 `hd_client/bin/` 即可零素材直接运行；如需加载外部社区高清包或角色 Mod，通过启动器「🧩 Mods 扩展中心」导入即可。

---

## English

`hd_client` is the **Zero-Asset Procedural HD-2D, 4P Team Player & In-RAM Mod Soft-Patch Engine** powering `yyh-ai v2.1.0` (C11 + OpenGL 3.3 + SDL2). It compiles strictly into **pure Win64 DLLs (`yyh_hd.dll` + `genesis_plus_gx_hd.dll` — zero custom `.exe` files)** hosted inside official PSF-signed `runtime/pythonw.exe`:

- **100% Copyright-Clean Base (Zero Bundled IP Derivative Art)**: No redrawn stages, portraits, or character sheets are bundled. The default engine renders **100% procedurally at runtime** from the user's own loaded ROM and live read-only VDP hardware layers (`~1.09 ms/frame` total / `0.74 ms` GPU):
  - **Read-Only Atomic VDP Snapshot Hook**: [`core_hook/yyh_vdp_export.c`](core_hook/yyh_vdp_export.c) atomically captures Genesis Plus GX VRAM/CRAM/VSRAM/SAT/registers at active scanline 192 with zero upstream patches and zero gameplay/physics changes.
  - **Built-in Procedural HD-2D Pipeline**: Dual-mode MDAPT anti-dither + 21-tap `xBRZ-4x` live VDP Plane B+A stage shader, 2-pass anti-dither `xBRZ-4x` + `Anime4K` Cel-Ink sprite shader (`F6`), ground-locked soft contact shadows (`F3`), adaptive HDR energy bloom (`F2`), and procedural vector 2P/4P (`1v1`/`2v2`/`1v3`/`4P FFA`) HUD with live-ROM synthesized `32×32 → 128×128` 4× Cel portraits and per-seat AI badges.
- **Native SEGA Team Player 4P + Isolated Multi-Controller Input**: Supports up to 4 simultaneous local humans (dual keyboard + 1–4 XInput/DirectInput gamepads) or up to 4 independent neural AIs in any mix, with 0-desync 4-port `.yyhrep.gz` HD replay playback.
- **Modular HD Packs (`hd_packs/`) & In-RAM Character Mod Soft-Patch (`.yyhpatch`)**:
  - Stacks optional user-provided L3 stage/portrait and L4 fighter `.zip` packs with automatic fallback to Procedural HD-2D (`F7` toggles loaded L4 fighter packs live).
  - Applies ephemeral `.yyhpatch` deltas strictly in volatile cartridge RAM without ever modifying the user's verified official ROM on disk.
- **Live Hotkeys**: `F1` cycle `HD-2D` / `Sony PVM CRT` / `Original Pixel` · `F2` Bloom · `F3` Soft Shadows · `F4` HD HUD · `F5` Instant Rematch · `F6` Cel-4x / Pixel Sprites · `F7` toggle loaded L4 Fighter Packs · `F9` Random Opponent/Stage · `F10` Live 68000 Hardware Hitboxes · `F11` Toggle AI Takeover · `F12` Lossless Screenshot · `Alt+Enter` Fullscreen.

### Reproducible Build from Source (Windows x64 + MSVC 2022)

1. Install **Visual Studio 2022 C++ Build Tools** and Python 3.12.
2. Check out unmodified upstream Genesis Plus GX at the verified commit:
   ```powershell
   git clone https://github.com/libretro/Genesis-Plus-GX.git hd_client/third_party/Genesis-Plus-GX
   git -C hd_client/third_party/Genesis-Plus-GX checkout 51348f65738b0c75f4b8b4488fbc67645e3769af
   ```
3. Build both DLLs:
   ```powershell
   python hd_client/build_core.py    # -> hd_client/bin/genesis_plus_gx_hd.dll
   python hd_client/build_client.py  # -> hd_client/bin/yyh_hd.dll
   ```
4. Place official `SDL2.dll` into `hd_client/bin/` — runs immediately with zero external artwork; optional community packs and `.yyhchar` fighter mods can be imported via the launcher's **Mods Hub**.
