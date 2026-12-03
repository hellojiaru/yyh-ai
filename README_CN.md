<div align="center">

# 幽游白书 · 魔强统一战 — 强化学习实战 AI (`yyh-ai v2.0.0`)

**全网首个公开可实战的 1994 世嘉 MD《幽游白书：魔强统一战》强化学习 AI + 4人自由联机 + 程序化高清 HD-2D + 统一 Mods 中心 & 角色工坊**
*全 11 角色 · V2.4 纯净四档单挑 AI (`4f/8f/12f/16f`) · 1v3 团战盲测 87.9% 胜率 · 1~4人本地同屏 & 4人混战 · 零素材程序化 HD-2D · 统一 Mods 扩展与订阅 · 角色工坊纯内存软补丁 · 60fps 零偏移回放 · 纯 CPU 零显卡*

[![Version](https://img.shields.io/badge/Release-v2.0.0-6366f1.svg)](https://github.com/hellojiaru/yyh-ai/releases/latest)
[![License: MIT](https://img.shields.io/badge/Launcher%20%26%20Studio-MIT-blue.svg)](#开源边界与许可声明)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11%20x64-0078D6.svg)](#三步开打无需-python无需独立显卡)
[![HD-2D](https://img.shields.io/badge/Renderer-Procedural%20HD--2D%20OpenGL%203.3-ec4899.svg)](#-零素材程序化高清-hd-2d-引擎与合规架构)
[![UI Language](https://img.shields.io/badge/UI-%E4%B8%AD%E6%96%87%20%7C%20English-38bdf8.svg)](#三步开打无需-python无需独立显卡)
[![CPU Only](https://img.shields.io/badge/Inference-CPU%20~0.22ms%20%40%2060fps-22c55e.svg)](#防作弊自证与技术边界)
[![ROM Support](https://img.shields.io/badge/ROM-日版%20%7C%20巴西官方%20%7C%20简中-f59e0b.svg)](#关于游戏-rom原生满分适配日版巴西官方版与简体中文版)
[![Replay](https://img.shields.io/badge/Replay-60fps%200偏移%20·%20~20KB-a855f7.svg)](#-本地-60fps-帧精确对局回放库yyhrepgz)
[![QQ Group](https://img.shields.io/badge/QQ%E4%BA%A4%E6%B5%81%E7%BE%A4-958687155-12B7F5.svg)](#致谢与联系)

[**English**](README.md) · **简体中文** · [**下载实战包 (v2.0.0)**](https://github.com/hellojiaru/yyh-ai/releases/latest) · [**v2.0.0 重磅升级**](#-v200-重磅升级亮点) · [**Mods 与角色工坊**](#-统一-mods-扩展中心与角色工坊character_studio) · [**实战视频**](#-精彩实战视频演示60fps-原版音效) · [**人类高手名人堂**](#-全网人类高手踢馆名人堂hall-of-fame) · [**QQ 交流群：958687155**](#致谢与联系) · [**B 站主页（暴走的回车）**](https://space.bilibili.com/1650370)

<br>

![幽游白书 AI 实战启动器 v2.0.0](docs/images/launcher_screenshot.png)

*▲ 0.2 秒秒开原生中英双语启动器（`v2.0.0`，右上角 `中文 | EN` 实时切换）：**四大模式自由席位编排**（`1v1 / 2v2 / 1v3 / 4人混战` + 一键快捷组合）、**多人控制器配对与改键中心**（双键盘 + 1~4 手柄物理隔离）、**统一 Mods 扩展中心**（高清包 / 角色 Mod / 用户自定义订阅）、**内置图文使用指南**与 **60fps 零偏移回放库***

</div>

---

## ✨ v2.0.0 重磅升级亮点

[观看 v2.0.0 实机演示（60 帧 MP4）](https://github.com/hellojiaru/yyh-ai/releases/download/v2.0.0/yyh_v200_readme_demo_60fps.mp4)

`v2.0.0` 将 `yyh-ai` 全面升级为集 **社区纯净 AI 实战、4 人本地联机、程序化 HD-2D、开放 Mods 扩展与原创角色工坊** 于一体的 100% 版权合规对战平台：

### 1. 全新 `V2.4` 真纯净四档单挑 AI（`V2.4S / V2.4A / V2.4B / V2.4C`）
- **严格遵循社区竞赛纯净规范**：原生训练即全面禁用 **冲 B 压制漏洞、移动后瞬发 22、换线守投**，同时具备远距主动聚气/发波推进（彻底消除远距发呆）与精准命中确认超必杀。
- **四档人类反应节奏 + 4 流派 + 单线模式**：采用双速节拍设计（连段与防反维持 4 帧 crisp 执行，立回按档位自然拉开反应窗口），覆盖 **V2.4S 宗师 (4f 巅峰)**、**V2.4A 高手 (8f，推荐试打)**、**V2.4B 进阶 (12f)** 与 **V2.4C 休闲 (16f)**；支持 4 种打法流派与 1v1 **单线模式** 一键切换。
- **零 PyTorch 纯 CPU 极速推理**：编译为 `models/v24_duel.onnx`（`11.62 MB`，ONNX Runtime CPU 单步仅 **`~0.22 ms`**，与原 PyTorch 模型最大 logit 误差 `< 7.1e-5`）。

### 2. 本地 1~4 人同机联机与全自由席位编排（`1v1 / 2v2 / 1v3 / 4人混战`）
- **原生 SEGA Team Player 4P 分线器硬件模拟**：单台电脑即可支持 **1~4 名真人玩家、最多 4 个独立神经网络 AI**（`V2.4S/A/B/C`、`V1.5 1v3 专精`、`V1.6 未禁止冲B`）与 **1994 原版电脑 PC** 在 `1P`–`4P` 任意混搭，并新增 **4人混战 (FFA)** 大逃杀模式！
- **一键快捷组合按钮**：`1人+AI vs 双AI`、`双人合作打AI`、`1人1AI vs 1人1AI`、`4人本地双打`、`3人联手讨伐 Boss AI`、`4人同屏大混战`、`全AI表演赛` 一键配齐。
- **多人控制器配对与改键中心**：支持 **双人同键盘零冲突**（`键盘1: WASD + J/K/L + U/I/O`、`键盘2: 方向键 + 小键盘 1~6`）与 **1~4 个 Xbox / PS / Switch / USB 摇杆** 智能自动隔离开设备，也支持逐席位手动指定物理控制器。

### 3. 统一 Mods 扩展中心 & YYH Character Studio 角色工坊
- **统一三栏 Mods 扩展中心（`🎨 高清材质` · `⚔️ 角色 Mod` · `🌐 订阅源列表`）**：
  - **100% 净空壳合规架构**：本体**零预置任何第三方版权美术包、零硬编码任何外部 Mod 链接**（订阅列表默认完全为空）。
  - 支持导入本地 `.zip` / `.yyhpack` / `.yyhchar` 扩展包，也支持玩家自行填写信任的社区订阅源（兼容 GameBanana 游戏/分类/单页、标准 JSON 订阅源与直链），内置全链路安全校验（**强制 HTTPS、512 MB 上限、MD5/SHA-256 校验、防 Zip-Slip 路径穿越、严禁可执行脚本与 Mega Drive ROM 文件头**）。
- **YYH Character Studio 角色工坊（[`character_studio/`](character_studio/)）+ 零改版 ROM 纯内存软补丁**：
  - 内置开源浏览器可视化工作台（`启动_角色工坊.bat`）与 OpenAPI REST Agent 接口（[`character_studio/AGENT_API.md`](character_studio/AGENT_API.md)），可从零创作 100% 原创 MD 格斗角色（112×112 4bpp VDP 精灵帧、9-bit CRAM 调色板、181 组判定框、参数化 68000 技能脚本与 32 KB Z80 语音库；首次启动自动生成 100% 原创官方示例角色 **「苍锋 / Azure Fang」**）。
  - 导出零版权 ROM 字节的 `.yyhchar` 包；开战时强制校验玩家自备官方原版 ROM（CRC32）并仅在易失性内存中动态编译应用 `.yyhpatch` 差分补丁，**硬盘上的原版 ROM 永远只读、零修改、绝不落盘任何改版 `.md` 文件**。

### 4. 内置双语新手指南（`📖 使用指南`）+ 四席位零偏移高清回放
- 启动器右上角新增完整图文 **「使用指南 / 完整新手手册」**，覆盖 3 步上手、各版本 AI 区别、2~4 人多手柄配对、Mods 扩展与回放排查；
- 回放系统升级支持 **4 人混战 (FFA) 与多席位混搭 0 偏移重演**，并新增局内 **`F12`** 一键无损截图。

---

## 🎨 零素材程序化高清 HD-2D 引擎与合规架构

在完全保留 1994 世嘉 MD 原版物理、受击框、帧数据与立体声音乐的前提下，开源 **C11 + OpenGL 3.3 高清客户端（[`hd_client/`](hd_client/)）** 默认以 **100% 零素材纯 GPU 程序化管线** 运行在实战与回放中：

<div align="center">

![Built-in Procedural HD-2D 与 1994 原版实时对比](docs/images/hd2d_compare_screenshot.png)

*▲ 实机 60fps OpenGL 3.3 零素材程序化高清直出（单帧总耗时仅 `1.09 ms` / GPU 仅 `0.74 ms`）：左为 1994 原版 320×192 像素，右为内置零素材程序化 HD-2D（实时反抖动 `xBRZ-4x` 双层舞台 + `F6` 赛璐珞高清人物 + 程序化 4× 矢量 HUD & 实时 ROM 解码 4× 头像 + 柔和地面阴影）*

</div>

- **只读原子 VDP 扫描线钩子（[`hd_client/core_hook/yyh_vdp_export.c`](hd_client/core_hook/yyh_vdp_export.c)）**：零修改上游 Genesis Plus GX 核心逻辑，实时分拆双卷轴背景、精灵与血条：
  - **实时反抖动 `xBRZ-4x` 双层视差舞台**：直接从本地 ROM 重建全 8 套战场，消除 16-bit 棋盘格/竖条纹抖动；
  - **2-Pass 赛璐珞动画风实时人物增强 (`F6`)**：5×5 去抖动 `xBRZ-4x` + `Anime4K` 护眼收细描边，全角色 0 闪烁（可随时按 `F6` 切回锐利像素）；
  - **1v1 / 2v2 / 1v3 / 4人混战 全模式程序化矢量 HUD**：实时 ROM 解码 4× 头像、阵亡灰化、红血满气超必杀闪烁、多席位独立 AI 版本徽章（`V2.4S/A/B/C` / `V1.5` / `V1.6`）、柔和地面阴影 (`F3`) 与自适应 HDR 泛光 (`F2`)；
  - **纯 Win64 DLL 架构（全包零自定义 `.exe`）**：`yyh_hd.dll` + `genesis_plus_gx_hd.dll` 直接托管于官方 PSF 签名的 `runtime/pythonw.exe`，零黑框、中文输入法底层免疫（`ImmAssociateContext`），并支持本地 MSVC 源码复现编译。

---

## 🧩 统一 Mods 扩展中心与角色工坊 (`character_studio/`)

- **高清扩展包规范（[`hd_packs/README.md`](hd_packs/README.md)）**：可按需导入社区 L3 舞台/头像包或 L4 高清角色图集包多包叠加，任意未覆盖层自动回退内置程序化 HD-2D（局内 `F7` 随时开关 L4 角色包）。
- **角色 Mod 规范（[`char_mods/README.md`](char_mods/README.md)）**：通过「🧩 Mods 扩展中心」导入原创 `.yyhchar` 角色包，仅对已认证官方原版 ROM 执行纯内存软补丁。
- **角色工坊（[`character_studio/AGENT_API.md`](character_studio/AGENT_API.md)）**：双击 `启动_角色工坊.bat` 或在 Mods 扩展中心内启动，支持可视化编辑与 AI Agent REST API 自动化创作。
- **合规与架构白皮书**：完整的版权红线、第三方许可清单与架构隔离规范详见 [`docs/IP_COMPLIANCE_AND_ARCHITECTURE_GUIDE.md`](docs/IP_COMPLIANCE_AND_ARCHITECTURE_GUIDE.md)。

---

## 🎬 精彩实战视频演示（60fps 原版音效）

> 所有演示录像均为 **原生 60fps + 世嘉 MD 原版立体声** 实机直出，画面血条上方实时显示对应 AI 的像素版本徽章，无剪辑拼接、无加速。**直接点击下方播放器即可在线观看（记得开声音）！**

### 1. 一打三最高难度电脑名局（`V5.0` / `V1.5` 独立多人战神）

**▶ 名局 1：幻海 (`V5.0`) 1v3 灵光清场（45.9s）** — 对阵 幽助 + 户愚吕兄 + 幻海 · **3/3 全歼（余血 92）** · 4 发超必杀 · 8 次 AOE 清场 · 主动安全回气 167 点

https://github.com/user-attachments/assets/9d81902d-f67c-48ca-b12d-3d0b54f30727

<details>
<summary><b>▶ 展开播放 名局 2：藏马 (<code>V5.0</code>) 1v3 换线控场（56.0s · 3/3 全歼余血 68 · 4 发超必杀 · 8 次 AOE 清场）</b></summary>

https://github.com/user-attachments/assets/5f44f0cd-7f59-4b88-af58-480e153617d1

</details>

### 2. 1v1 跨流派对攻名局（`V6.4` / `V1.6` 四流派大师）

**▶ 名局 1：幽助（猛攻）vs 户愚吕弟（防反）（34.1s）** — **0 血极限绝杀 KO！** 超必杀命中 **5 次（伤 166）** · 最高单套连招 64 伤

https://github.com/user-attachments/assets/89a8f574-3963-4d78-ba7b-18bf5d1386dc

<details>
<summary><b>▶ 展开播放 名局 2：酎（控场）vs 桑原（防反）（36.2s · 桑原 1 滴血惊天翻盘 KO · 超必杀命中 2 次）</b></summary>

https://github.com/user-attachments/assets/62f12499-f2a2-4044-bb48-4f73c8541dc8

</details>

---

## 📼 本地 60fps 帧精确对局回放库（`.yyhrep.gz`）

<div align="center">

![本地对局回放库](docs/images/replay_library_screenshot.png)

*▲ 内置「本地对局回放库」：每局自动保存仅 ~13–35 KB，支持星标永久收藏、双击秒开 60fps 原声（或 HD-2D 高清）重放、一键定位分享文件*

</div>

- **自动静默留档，支持全 4 种模式**：超过 3 秒的对局（含 `1v1`、`2v2`、`1v3` 与 `4人混战`）均自动保存至本地 `replays/`（自动滚动保留最近 200 局，`★ 收藏` 移入 `replays/starred/` 永不清理）。
- **100% 本地零上传 + 一键定位复现**：所有 `.yyhrep.gz` 绝不联网上传；如实战遇 AI 异常，点击 **`定位文件`** 将约 20 KB 录像拖入 [GitHub Issue](https://github.com/hellojiaru/yyh-ai/issues/new) 即可 100% 帧精确复现并查看 AI Top-3 决策概率分布。

---

## 三步开打（无需 Python、无需独立显卡）

1. **下载并完整解压**：前往 [**Releases 页面**](https://github.com/hellojiaru/yyh-ai/releases/latest) 下载 **`YYH-AI-v2.0.0-Windows-x64.zip`** 并**完整解压**到一个普通文件夹（**0 自定义 `.exe`、0 商业 ROM、0 预置存档、0 预置版权美术包**）。
2. **双击启动并导入自备 ROM（仅需一次）**：双击 **`运行启动器.bat`**（中文）或 **`Launch_YYH_AI.bat`**（英文），约 0.2 秒弹出图形启动器（右上角 `中文 | EN` 实时切换）。点顶部 **「选择 / 更换 ROM」** 导入您合法拥有的《魔强统一战》ROM（支持 `.md / .bin / .gen / .smd / .zip`）；首次冷启动自动生成 0 延迟缓存约 2–4 秒，此后每局 < 1 秒直达战斗。
3. **选模式 / 配手柄，点 `▶ 启动实战`！**：在上方切换 `1v1 / 2v2 / 1v3 / 4人混战` 或点一键 **「快捷组合」**，在 **「🎮 多人控制器配对与改键中心」** 中配对双键盘或 1~4 个手柄（插上即玩），点 **`▶ 启动实战`** 即可开打！

<div align="center">

![原生中文手柄改键与实时测试](docs/images/gamepad_dialog_screenshot.png)

*▲ 内置中文控制器改键与实时按键测试弹窗：支持双键盘零冲突 + 1~4 手柄热插拔与双预设一键套用*

</div>

<details>
<summary><b>展开查看默认双键盘 / 手柄键位与全部实战热键</b></summary>

| 动作 | 键盘 1（默认 1P） | 键盘 2（默认 2P） | Xbox / PS 手柄（即插即用） |
| :--- | :---: | :---: | :---: |
| 移动 / 跳跃 | `W / S / A / D` | `↑ / ↓ / ← / →` | 十字键 / 左摇杆 |
| 轻攻 / 必杀 (A) | `J` | `小键盘 1` | `X` / 方块 |
| 重攻 / 长按聚气 (B) | `K` | `小键盘 2` | `A` / 叉 |
| 防御 (C) | `L` | `小键盘 3` | `Y` / 三角 |
| 后撤 (X) / 换线 (Y) / 前冲 (Z) | `U / I / O` | `小键盘 4 / 5 / 6` | `B` / `LB` / `RB` |
| 暂停 / 确认 | `Enter` | `小键盘 0` | `Start` |

**实战中热键**：
- **`F1`**：高清模式下实时切换 `程序化 HD-2D` / `CRT 扫描线` / `1994 原版像素`
- **`F2` / `F3` / `F4` / `F6` / `F7`**：分别开关 `HDR 泛光` / `脚底软阴影` / `高清 HUD` / `赛璐珞高清人物` / `外部 L4 角色包`
- **`F5` / `F9`**：0.3 秒原阵容重开 / 随机换将换图
- **`F10` / `F11` / `F12`**：隐显底条 / 随时暂停或恢复 AI 接管 / 无损截图
- **`Alt + Enter`**：全屏 / 窗口切换（回放中 `Space` 暂停/继续）

</details>

---

## 关于游戏 ROM（原生满分适配日版、巴西官方版与简体中文版）

本仓库与发行包**不包含、也不提供任何商业游戏 ROM 下载链接**，请使用您合法拥有的卡带镜像：

| 状态指示 | 适配版本 | 精确体积 | CRC32 校验码 | 实测结论 |
| :---: | :--- | :---: | :---: | :--- |
| 🟢 **绿灯认证** | **日版原版**（1994 SEGA · No-Intro：`Yu Yu Hakusho - Makyou Toitsusen (Japan)`） | `3,145,728 bytes` | `71CEAC6F` | **100% 原生满血适配**（名人堂认证 · 60Hz NTSC · 支持角色 Mod 软补丁） |
| 🟢 **绿灯认证** | **巴西官方版《Sunset Fighters》**（1999 Tec Toy · No-Intro：`Yuu Yuu Hakusho - Sunset Fighters (Brazil)`） | `3,145,728 bytes` | `FE3FB8EE` | **100% 战斗引擎原生适配**（2.25 MB 核心引擎 0 字节差异 · 60Hz NTSC · 支持角色 Mod） |
| 🟢 **绿灯认证** | **模拟天下简体中文版（2002）**（`.smd` 自动解交错） | `3,145,728 bytes` | `3AFFA6CC` | **100% 原生满血适配**（2.32 MB 战斗引擎 0 字节差异 · 中日跨 ROM 回放零偏移互通） |
| 🟡 **黄灯兼容** | 其它民间汉化版 / 英化版 / 改版 ROM | — | — | 直接放行可玩（如改版变动开场菜单可在「⚙ 高级」中选手动进局；角色 Mod 仅限 🟢 绿灯原版） |

---

## AI 阵容与硬核实测战绩

### `v2.0.0` 可选 AI 引擎一览
| 画面徽章 | 定位 | 核心特点 |
| :---: | :--- | :--- |
| **`V2.4S` / `V2.4A` / `V2.4B` / `V2.4C`** | **v2.0 全新社区纯净 1v1 AI** | 禁用冲 B / 瞬发 22 / 换线守投 · 四档人类节奏 (`4f/8f/12f/16f`) · 4 流派 + 单线模式 · CPU ONNX 仅 `~0.22 ms/步` |
| **`V1.5`** *（核心 `V5.0`）* | **多人乱斗团战专家** | 6M 参数多目标注意力架构，专为 `1v3`、`2v2`、`4人混战` 打造 |
| **`V1.6`** *（核心 `V6.4`）* | **无限制四流派 1v1 AI** | 保留完整旧版冲 B 压制与四流派自由切换（猛攻/控场/诡道/防反） |
| **`CP`** | **1994 游戏原版电脑** | 调用原版 ROM 内置电脑（`最高难度 / 困难 / 普通 / 简单`） |

### 已验证双盲战绩（原版 Genesis Plus GX 引擎全量盲测）
- **1v3 最高难度电脑（`V5.0` / `V1.5`）**：未见阵容 **`145/165（87.9%）`** ｜ 未见随机种子 **`136/165（82.4%）`**（藏马 `30/30`、阵 `30/30` 双盲全胜）。
- **1v2 最高难度电脑（`V5.0` / `V1.5`）**：未见阵容 **`55/55（100.0%）`** ｜ 未见随机种子 **`95/99（96.0%）`**。
- **1v1 最高难度 Super CPU 胜拔**：**`V3.3`** `33/33` 全通（`363/363` 回合 `100.0%`）；**`V6.4` / `V1.6`** `11/11` 全角色全通（`121/121` 回合 `100.0%`，对阵 V3.3 KO 率 `97.5%`）。

---

## 防作弊自证与技术边界

全部模拟器交互与回放桥代码（[`lua/play_vs_ai.lua`](lua/play_vs_ai.lua)、[`lua/bootstrap_states.lua`](lua/bootstrap_states.lua)）以及高清客户端源码（[`hd_client/`](hd_client/)）**100% 开源可审计**：
1. **战斗中零修改游戏数据**：绝不修改双方血量、灵力、坐标、眩晕值、受击框、无敌帧或攻击判定。
2. **100% 纯合法 6 键手柄输入**：AI 仅通过标准世嘉 6 键手柄接口输出操作。
3. **固定决策节拍（`4f`–`16f`）**：巅峰 4 帧（`~66.7ms`）决策一次，绝非 1 帧读招反制脚本。
4. **坦诚披露技术边界**：读取公开 68000 RAM 战局状态（RAM 状态强化学习）；仅开局瞬间写入选人/场次/4P 编排字节以 1 秒直达战斗；纯 CPU ONNX 推理单步仅 **`~0.22–0.81 ms`**。

---

## 🏆 全网人类高手踢馆名人堂（Hall of Fame）

> 原版最高难度电脑终究是 1994 年的逻辑，**欢迎全网魔强老炮、游聚与 Fightcade 大神前来挑战 `V2.4S 宗师` 或 `V1.6`！**

| 挑战者 ID | 主力角色 | 挑战档位（版本徽章） | FT10 比分（人 : AI） | 实战录像链接 |
| :--- | :---: | :---: | :---: | :--- |
| *虚位以待，欢迎成为第一位刻名者！* | — | `V2.4S 宗师` / `V1.6` | — | [提交你的挑战录像 Issue →](https://github.com/hellojiaru/yyh-ai/issues/new) |

**FT10 规则**：1v1 对战 `V2.4S` 或 `V1.6`，使用 🟢 **绿灯认证 ROM**（日版 `71CEAC6F` / 巴西官方 `FE3FB8EE` / 简中 `3AFFA6CC`），60fps 原速（高清 HD-2D 与 BizHawk 均可），保留顶部 AI 版本徽章（可用 `F10` 隐底条），禁大赛公认卡死性恶性 Bug；上传完整录像并在 Issue 提交 `[Hall of Fame]`（强烈推荐附上 `.yyhrep.gz` 回放）！

---

## 主播 / UP 主 / 社区办赛免授权声明

欢迎主播、B 站 / 抖音 / YouTube 创作者与怀旧格斗社区**完全免费**使用 **`yyh-ai`** 游玩、直播、录屏、举办挑战赛或二次创作，只需注明来源 `GitHub: hellojiaru/yyh-ai`（B 站可 `@暴走的回车`）。严禁任何形式的商业售卖、付费网盘引流或捆绑商业 ROM 分发。

---

## 开源边界与许可声明

| 模块 | 许可协议 | 说明 |
| :--- | :---: | :--- |
| 启动器、多人席位引擎、Mods 订阅解析、Lua 防作弊回放桥、引导器与文档 | **MIT License** | 本仓库全量开源 |
| 程序化 HD-2D & 4P OpenGL 3.3 客户端源码（[`hd_client/src/`](hd_client/src/)） | **MIT License** | 纯 C11 源码公开，支持本地 MSVC 复现编译 |
| YYH Character Studio 角色工坊与内存软补丁编译器（[`character_studio/`](character_studio/)） | **MIT License** | 100% 原创 Web IDE、Agent API 与参数化 68000 引擎 |
| Genesis Plus GX 核心 DLL 与只读 VDP 钩子（[`hd_client/core_hook/`](hd_client/core_hook/)） | **Genesis Plus GX Non-Commercial** | 未改上游核心（`51348f6`）+ 48 行只读导出钩子；详见 [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) |
| 独立推理核心 (`core/yyh_infer.py`) 与 Actor-only ONNX 权重 | **免费社区非商业许可** | 随 Release 分发，免费游玩/直播/研究/办赛 |
| 随包附带的 BizHawk 2.11.1、SDL2、stb、Python 3.12、NumPy、Pillow、ONNX Runtime | **MIT / zlib / BSD / PSF / HPND** | 完整版权与许可声明见 [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) |
| 强化学习训练框架与奖励工程代码 | **闭源 / 内部研究** | 私有训练代码 |
| 商业游戏 ROM / 存档 / 第三方 IP 衍生素材包 | **绝不包含** | 版权归 Treasure / SEGA / 富坚义博 / 集英社等权利方所有；详见 [IP 合规与架构白皮书](docs/IP_COMPLIANCE_AND_ARCHITECTURE_GUIDE.md) |

---

## 致谢与联系

- 致敬 **Treasure / SEGA** 在 1994 年缔造的跨时代四人格斗神作，致敬 Fightcade、游聚、B 站与全球《魔强统一战》玩家社区。
- 底层驱动：[**Genesis Plus GX**](https://github.com/ekeeke/Genesis-Plus-GX) · [**SDL2**](https://www.libsdl.org/) · [**stb**](https://github.com/nothings/stb) · [**BizHawk**](https://github.com/TASEmulators/BizHawk) · [**ONNX Runtime**](https://github.com/microsoft/onnxruntime) · [**Pillow**](https://python-pillow.org/)。
- **作者**：**暴走的回车 | Runaway Enter Key** — [B 站主页](https://space.bilibili.com/1650370) · YouTube `@asmrjourney-o1k` · X `@jarrett75079144`
- **QQ 开源技术交流群**：**幽游白书MD开源技术交流群**（群号：`958687155`）—— 欢迎 AI 对战交流、回放分享、Mods 与角色工坊创作及开源技术探讨（注：仅作开源技术与玩法交流，群内严禁分享商业游戏 ROM）
- **Bug 反馈 / 回放投稿 / 名人堂踢馆**：欢迎提交 [GitHub Issue](https://github.com/hellojiaru/yyh-ai/issues)！
