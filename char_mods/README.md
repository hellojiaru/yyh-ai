# Character Mods Directory (`char_mods/`) / 角色 Mod 目录

[English](#english) · [简体中文](#简体中文)

---

## 简体中文

本目录用于存放由 **YYH Character Studio（角色工坊）** 或社区创作者导出的纯原创角色 Mod 包（`.yyhchar`）。

### 合规与安全原则
- **零版权 ROM 数据**：`.yyhchar` 仅包含创作者原创的精灵帧 PNG、调色板/帧数据/判定框/技能 JSON 与 WAV 配音，**绝对不包含任何世嘉/Treasure 原版游戏 ROM 字节**。
- **官方原版 ROM 强校验**：主启动器在挂载角色 Mod 时，强制校验玩家本地配置的 ROM 是否为已认证的官方原版（日版 `71CEAC6F` / 巴西官方 `FE3FB8EE` / 认证中文 `3AFFA6CC`）。
- **纯内存热挂载（零 ROM 落盘修改）**：启动游戏时，引擎仅在易失性内存中生成临时 `.yyhpatch` 差分补丁并动态应用到官方原版 ROM，硬盘上的原版 ROM 始终只读、从不修改，也不会生成任何改版 `.md` 文件。

### 使用方式
1. 打开主启动器（`运行启动器.bat`），点击 **「🧩 Mods 扩展中心（高清/角色/订阅）」** → 切换至 **「⚔️ 角色 Mod」** 导入 `.yyhchar` 并启用（或在 **「🌐 订阅源列表」** 中填写你信任的社区订阅源一键拉取）。
2. 或在角色工坊（`启动_角色工坊.bat`）中设计完原创角色后，点击 **「一键安装到主启动器」** 自动发布到本目录。

---

## English

This folder stores copyright-free `.yyhchar` custom character Mod packages created with **YYH Character Studio (`character_studio/`)** or community authors.

### Compliance & Safety Principles
- **Zero Copyrighted ROM Bytes**: `.yyhchar` archives contain only original PNG sprite frames, JSON palettes/hitboxes/skills metadata, and WAV audio — **never any Mega Drive ROM data** (ROM files, executables, and Zip-Slip paths are strictly rejected at import).
- **Verified Official ROM Gate**: Mounting a Character Mod requires a CRC32-verified legal base ROM (`71CEAC6F` Japan / `FE3FB8EE` Brazil *Sunset Fighters* / `3AFFA6CC` CN).
- **100% In-RAM Runtime Soft-Patch**: At launch, the engine compiles an ephemeral `.yyhpatch` binary delta applied strictly in volatile RAM. Your original ROM file on disk is **never modified** and no patched `.md` ROM is ever written.

### How to Use
1. Open the launcher (`Launch_YYH_AI.bat`), click **Mods Hub (HD Packs / Fighters / Feeds)** → **Character Mods** to import & activate a `.yyhchar` file (or add your own trusted community feed URL in the **Subscriptions** tab).
2. Or launch **YYH Character Studio** (`启动_角色工坊.bat` / `python character_studio/run_studio.py`) to build your own original Mega Drive fighter and install it directly into this directory.
