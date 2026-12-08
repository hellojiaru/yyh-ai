<div align="center">

# 幽游白书 · 魔强统一战 — 强化学习实战 AI (`yyh-ai v3.0.5`)

**全网首个公开可实战的 1994 世嘉 MD《幽游白书：魔强统一战》强化学习 AI + 60fps 回滚公网联机 + Electron 3.0 统一桌面端 + 三大 AI 创作工坊（角色 / 高清 / 地图）**
*全 11 角色 · V3.0 单局自适应四档纯净 AI (`4f/8f/12f/16f`) · 公网 60fps GGPO 回滚联机 (`lobby.yyh-ai.com`) · 原版菜单自动 AI 托管 & 顶部 OSD · 角色/高清/地图三大内置工坊 + 一键复制 Agent 提示词 · Ed25519 签名在线增量热更 (`updates.yyh-ai.com`) · 纯 CPU 零显卡*

[![Website](https://img.shields.io/badge/Official%20Site-yyh--ai.com-22e6ff.svg)](https://yyh-ai.com)
[![Version](https://img.shields.io/badge/Release-v3.0.5-6366f1.svg)](https://github.com/hellojiaru/yyh-ai/releases/latest)
[![License](https://img.shields.io/badge/License-Source--Available%20NC-orange.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11%20x64-0078D6.svg)](#三步开打无需-python无需独立显卡)
[![HD-2D](https://img.shields.io/badge/Renderer-Procedural%20HD--2D%20OpenGL%203.3-ec4899.svg)](#-零素材程序化高清-hd-2d-引擎与合规架构)
[![UI Language](https://img.shields.io/badge/UI-%E4%B8%AD%E6%96%87%20%7C%20English-38bdf8.svg)](#三步开打无需-python无需独立显卡)
[![CPU Only](https://img.shields.io/badge/Inference-CPU%20~0.33ms%20%40%2060fps-22c55e.svg)](#防作弊自证与技术边界)
[![ROM Support](https://img.shields.io/badge/ROM-日版%20%7C%20巴西官方%20%7C%20简中-f59e0b.svg)](#关于游戏-rom原生满分适配日版巴西官方版与简体中文版)
[![QQ Group](https://img.shields.io/badge/QQ%E4%BA%A4%E6%B5%81%E7%BE%A4-958687155-12B7F5.svg)](#致谢与联系)

[**English**](README.md) · **简体中文** · [**官网高速直连 (yyh-ai.com)**](https://yyh-ai.com/#download) · [**下载实战包 (v3.0.5)**](https://github.com/hellojiaru/yyh-ai/releases/latest) · [**v3.0.5 重磅升级**](#-v305-重磅升级亮点) · [**三大创作工坊**](#-统一-mods-扩展中心与角色工坊character_studio) · [**实战视频**](#-精彩实战视频演示60fps-原版音效) · [**人类高手名人堂**](#-全网人类高手踢馆名人堂hall-of-fame) · [**QQ 交流群：958687155**](#致谢与联系) · [**B 站主页（暴走的回车）**](https://space.bilibili.com/1650370)

<br>

![幽游白书 AI 实战启动器](docs/images/launcher_screenshot.png)

*▲ 0.2 秒秒开原生中英双语启动器（右上角 `中文 | EN` 实时切换）：**四大模式自由席位编排**（`1v1 / 2v2 / 1v3 / 4人混战` + 一键快捷组合）、**多人控制器配对与改键热重载**（双键盘 + 1~4 手柄物理隔离）、**统一 Mods 扩展中心**（高清包 / 角色 Mod / 用户自定义订阅）、**内置图文使用指南**与 **60fps 零偏移回放库***

</div>

---

## ✨ v3.0.5 重磅升级亮点

> **官方网站**：[https://yyh-ai.com](https://yyh-ai.com) · **公网联机大厅**：`https://lobby.yyh-ai.com`（香港 BGP 中继 `relay-hk.yyh-ai.com:19991`）· **增量热更源**：`https://updates.yyh-ai.com`

> **v3.0.5 全栈稳定版 — 社区 Mod 订阅一键下载修复 + 启动脚本/联机/去 Tk 全面验证**（完整包含 `v3.0.1`–`v3.0.4` 全部更新）：
> - **彻底修复社区订阅（GameBanana 等）一键下载安装失败**：修复 `scripts/launcher_api.py` 调用 `download_and_inspect_mod_archive()` 的参数名与返回值解包错位，升级前端下载进度条为基于 `job_id` 的实时 MB 进度与明确成功/报错提示，并补齐 MD5/SHA-256 校验、三类 Mod（高清包/角色/地图）安装后自动启用与临时文件清理（已实测 GameBanana 46.3 MB 高清包全链路一键下载安装生效）。
> - **纯 ASCII + 严格 CRLF 双入口与零 Tkinter 精简**：根目录仅保留中文 **`运行启动器.bat`** 与英文 **`Launch_YYH_AI.bat`**（彻底根治中文 Windows `cmd.exe` 报错乱码，中文/括号路径 0 报错），移除 `6,600+` 行废弃 Tk 代码及 `runtime/tcl/`，在线热更自动清理旧版 5 个多余 `.bat`。
> - **完整包含 v3.0.2 & v3.0.1 联机回滚修复**：`genesis_plus_gx_hd.dll` 6 键手柄/分插器/YM2612 回滚状态机零偏移持久化（5,254 帧实测 0 偏移）、2.5 秒异常中止画面提示、ACK 驱动 512 帧 GGPO 抗丢包防卡死、无感重登与僵尸房清理。

`v3.0` 是项目迄今最大规模的里程碑换代，带来 **V3.0「事不过三」单局自适应旗舰 AI、全新 Electron 3.0 统一桌面端、零 ROM 公网 60fps 回滚联机大厅、内置三大 AI 创作工坊（角色 / 高清 / 地图）、1994 原版菜单自动 AI 托管与 Ed25519 签名在线增量热更**：

### 1. 全新 `V3.0` 单局「事不过三」深度自适应四档纯净 AI（`V3.0S / V3.0A / V3.0B / V3.0C`）
- **16 维局内战情记账本（`InRoundAdaptTracker` + Adapt-FiLM / Adapt-LoRA）**：纯人类可观测信号驱动 AI 在单局内动态识破对手套路（重复吃投、弹幕陷阱、跳入被对空、连防僵局），彻底消除错线空挥并支持单线模式自动归位自愈；
- **全 11 角色纯净规则巅峰战力**：严格禁用冲 B 压制漏洞、移动后瞬发 `22` 与换线守投，完整对齐 1994 原版黄星摇醒与 352 组全组合推理一致性，独立导出 Actor-only `models/v30_duel.onnx`（`11.76 MB`，纯 CPU 推理仅 **`~0.33 ms/步`**，与 PyTorch 最大 logit 误差 `2.59e-4`）。

### 2. 全新 Electron 3.0 统一桌面端 & 内置三大 AI 创作工坊（含 `.agents/skills`）
- **零版权素材默认原版像素 + 无重启热切高清**：首次启动实时从用户本地合规 ROM 解码 1994 原版 11 人头像与 8 大双层舞台；在「模组中心」开启外部高清包后无需重启毫秒级热切换；
- **三大独立隔离创作工坊（WebContentsView 懒启动）**：
  - **角色工坊（`character_studio/` v2.0）**：支持原创像素角色与 `13 KB` 纯 JSON 原版技能魔改，随包附带 `azure_fang`、`crimson_fist`、`cen_xian`（岑弦）、`lu_zhao`（芦照）、`mod_yusuke_awakened`、`mod_toguro_100pct` 等 100% 原创/纯 JSON 示例；
  - **高清工坊（`hd_studio/` v1.1）**：L4 赛璐璐精灵图集制作、洋葱皮对齐、一键派生 2P–4P 异色皮与轻量增量 `.yyhpack` 打包；
  - **地图工坊（`stage_studio/` v1.0）**：2048×1024 双层无缝视差舞台、60fps OpenGL 天气着色器（雨/樱/熔岩余烬/雷暴）、68000 WRAM 实时地形机关与循环 WAV BGM；
  - 顶栏一键 **「🤖 复制提示词」** 并随包内置 `.agents/skills/` 全部 5 份规范手册，粘贴给 Codex / Claude / Antigravity 即可端到端协作开发 Mod！

### 3. 公网 60fps GGPO 回滚联机大厅（零 ROM · Ed25519 免密鉴权）
- 客户端默认直连 **`https://lobby.yyh-ai.com`** 与香港 BGP UDP 中继 **`relay-hk.yyh-ai.com:19991`**（仅交换手柄字节、零 ROM 传输）；
- 支持 **1v1 官方天梯排位（FT2 + 排队期间 V3.0 AI 热身）**、**好友自建房（支持公开/密码房、Mod SHA-256 握手校验与观战）**、双端 WRAM 哈希共识结算与反作弊审计，且支持客户端独立渲染解耦（各用原版像素或各自高清包零 Desync）。

### 4. 1994 原版标题菜单全兼容 AI 托管 + L4 GPU 异色重映射 + Ed25519 在线增量热更
- **「🕹 原版菜单」直通入口 + 顶部半透明 OSD**：带着高清包、Mod 与 AI 托管直接进入 1994 原版菜单（支持 2v2 团体赛/锦标赛/连战/混战，自动按人数路由 `V3.0` / `V1.5`，训练模式绝不劫持木桩，按 `F11` 随时切回原版 CPU）；修复原版菜单多局与 2v2 队服 L4 动态着色；
- **Ed25519 签名双层增量在线更新**：点击顶栏 `v3.0.2` 即可连接 `https://updates.yyh-ai.com`（Cloudflare 边缘缓存 + GitHub Releases 自动容灾），日常更新仅需下载 `~1–3 MB` 核心补丁并支持断点续传、失败自动回滚与用户数据绝对隔离。

---

## ✨ v2.1.0 历史更新亮点

[观看 v2.1.0 实机演示（60 帧 MP4）](https://github.com/hellojiaru/yyh-ai/releases/download/v2.1.0/yyh_w4_readme_demo_60fps.mp4) · [B 站完整版](https://www.bilibili.com/video/BV1TLkYz8Erz/)

`v2.1.0` 在 `v2.0.0` 100% 版权合规净空壳架构基础上，全面升级 **V2.7 抗远程四档 AI、YYH Character Studio v2.0 角色工坊与原版技能魔改引擎、HD-2D `F10` 实时 68000 硬件判定框调试与改键热重载**，并将全项目统一升级为 **非商业源码开放许可（`YYH-AI Non-Commercial Source-Available License v1.0`）**：

### 1. 全新 `V2.7` 抗远程 & 三段凌空刃四档纯净 AI（`V2.7S / V2.7A / V2.7B / V2.7C`）
- **抗人类针对性套路全面强化**：在严格遵循社区竞赛纯净规范（原生禁用 **冲 B 压制漏洞、移动后瞬发 22、换线守投**）的基础上，专项攻克远距弹幕封锁与桑原三段凌空刃陷阱——**6 大人类压测原型（换线跳投 / 骗招对空 / 骗超杀反击 / 角落牵制 / 弹幕封锁 / 三段距离陷阱）胜率全部达到 `100.0%`**，双线/单线抗远程与凌空刃测试胜率 **`90.9%–100.0%`**！
- **原生 68000 黄星摇醒 + 补齐桑原近距凌空刃 + 涌现 4 分身**：
  - 严格对齐 1994 ROM（`0x01A28E`）硬件机制，为 4 档 AI 加入按人类手速分级的原生黄星摇醒（`V2.7S` ~30Hz / `V2.7A` ~20Hz / `V2.7B` ~12Hz / `V2.7C` ~7.5Hz）；
  - 补齐桑原近距凌空刃（`28+C`），独立推理核 `core/yyh_infer.py` 100% 对齐；
  - 纯胜率自然涌现 4 组差异化战术分身，继续提供 **V2.7S 宗师 (4f)** / **V2.7A 高手 (8f，推荐试打)** / **V2.7B 进阶 (12f)** / **V2.7C 休闲 (16f)** 及 1v1 **单线模式**。
- **零 PyTorch 纯 CPU 极速推理**：独立导出 Actor-only `models/v27_duel.onnx`（`11.62 MB`，ONNX Runtime CPU 单步仅 **`~0.24 ms`**，352 组全角色/流派/帧频/单双线对齐 PyTorch 最大 logit 误差 `1.58e-4`）。

### 2. 全新 YYH Character Studio v2.0 角色工坊 & 全项目非商业源码开放许可升级
- **原创角色 + 零素材原版 11 人技能魔改双工作流**：
  - 全新纯内存原版解码器与共享入口跳板隔离（[`vanilla_decoder.py`](character_studio/vanilla_decoder.py) / [`native_skills.py`](character_studio/native_skills.py)），支持在硬盘 **0 原版精灵 / 0 改版 ROM 落盘**的前提下，为原版 11 角色制作深度技能魔改（`hybrid` / `vanilla` / `replace`）与全新原创角色；
  - 全新 **Skill-Forge 68000 声明式脚本引擎 + 5 项硬件静态防呆体检器（[`skill_forge.py`](character_studio/skill_forge.py)）**：无需手写汇编即可构建灵光镜弹反、蓄力磨血对波（`hold_charge_beam`）、多槽不冲突 VRAM 弹幕、全屏时停超杀、当身反击、命中确认派生、瞬移绕背与霸体攻倍等硬核 1994 战斗机制；
  - 新增 **硬件级 `0x01EB40` 碰撞框对齐、原版体型标尺（浦饭 63px / 桑原 71px / 仙水 80px）、防缩水审计与全角色等比缩放（[`quality_tools.py`](character_studio/quality_tools.py)）**、**AI 原画转 MD 精灵预设（`ai_concept`）**、**8 槽 FX 硬件镜像打包（`h_mirror` / `hv_quad` 最高省 75% 瓦片，[`fx_builder.py`](character_studio/fx_builder.py)）**、**双 Mod 快照隔离自动化测试（[`bizhawk_harness.py`](character_studio/bizhawk_harness.py)）**、**纯内存 60fps 立体声招式演示录屏器（[`video_recorder.py`](character_studio/video_recorder.py)）** 与零样板 Python SDK（[`studio_client.py`](character_studio/studio_client.py)）；
  - 便携发行包随附 **两份 100% 原创无版权争议示例角色**：**「苍锋 / Azure Fang」**（`azure_fang.yyhchar`）与 **「赤炎拳圣 / Crimson Fist」**（`crimson_fist.yyhchar`）。
- **全项目统一非商业源码开放协议（保护玩家社区生态，防止商业平台白嫖换皮）**：
  - 自 commit `76e73f0`（`v2.1.0+`）起，整个 `yyh-ai` 项目（启动器、HD-2D 客户端源码 `hd_client/src/`、Lua 防作弊桥、角色工坊 `character_studio/`、独立推理核与 ONNX 权重）统一适用根目录 **[`LICENSE`](LICENSE)（`YYH-AI Non-Commercial Source-Available License v1.0`）**：对个人玩家、开发者、主播与非营利社区**永久免费、源码全透明可审计**，创作者产出的 100% 原创 `.yyhchar` / `.yyhpatch` / `.yyhpack` / `.yyhrep.gz` **完全归创作者本人所有**；同时严禁任何商业化变现，严禁第三方对战平台/游戏大厅/模拟器盒子集成嵌入或换皮再分发；
  - 链接上游的 `hd_client/core_hook/` 随上游继续遵循 **Genesis Plus GX Non-Commercial** 许可；历史已发布的 `v1.0.0`–`v2.0.0`（截至 `76e73f0`）代码快照保留其发布时附带的许可（AI 权重自始即为非商业许可）。

### 3. HD-2D 实时 68000 硬件判定框调试 (`F10`)、改键热重载与 4P 多 Mod 优化
- **实时 68000 硬件判定框调试（`F10` / `⚙ 高级`）**：按 1994 ROM 汇编（`0x01EBA4`）精确校准，对战与回放中随时按 **`F10`**（经典 BizHawk 按 `H`）即可实时开关所有角色与飞弹的 `攻 ATK / 防 GRD / 受 HRT / 推 PSH` 真实判定框；
- **改键保存实时热重载**：实战中途打开「🎮 多人控制器配对与改键中心」修改键位或手柄并点击 **「保存并应用」**，对战窗口即刻无缝生效，无需重开游戏；
- **多槽位角色 Mod 并发挂载 + 中文/英文 Mod HUD 名牌 + 4P 同角色高对比配色**：完整修复同角色混战配色冲突，支持 Mod 角色自定义中文 HUD 名称，并加固外部 L4 高清角色包的子对象飞弹保护。

---

## 🎨 零素材程序化高清 HD-2D 引擎与合规架构

在完全保留 1994 世嘉 MD 原版物理、受击框、帧数据与立体声音乐的前提下，源码全公开的 **C11 + OpenGL 3.3 高清客户端（[`hd_client/`](hd_client/)）** 默认以 **100% 零素材纯 GPU 程序化管线** 运行在实战与回放中：

<div align="center">

![Built-in Procedural HD-2D 与 1994 原版实时对比](docs/images/hd2d_compare_screenshot.png)

*▲ 实机 60fps OpenGL 3.3 零素材程序化高清直出（单帧总耗时仅 `1.09 ms` / GPU 仅 `0.74 ms`）：左为 1994 原版 320×192 像素，右为内置零素材程序化 HD-2D（实时反抖动 `xBRZ-4x` 双层舞台 + `F6` 赛璐珞高清人物 + 程序化 4× 矢量 HUD & 实时 ROM 解码 4× 头像 + 柔和地面阴影）*

</div>

- **只读原子 VDP 扫描线钩子（[`hd_client/core_hook/yyh_vdp_export.c`](hd_client/core_hook/yyh_vdp_export.c)）**：零修改上游 Genesis Plus GX 核心逻辑，实时分拆双卷轴背景、精灵与血条：
  - **实时反抖动 `xBRZ-4x` 双层视差舞台**：直接从本地 ROM 重建全 8 套战场，消除 16-bit 棋盘格/竖条纹抖动；
  - **2-Pass 赛璐珞动画风实时人物增强 (`F6`)**：5×5 去抖动 `xBRZ-4x` + `Anime4K` 护眼收细描边，全角色 0 闪烁（可随时按 `F6` 切回锐利像素）；
  - **1v1 / 2v2 / 1v3 / 4人混战 全模式程序化矢量 HUD**：实时 ROM 解码 4× 头像、Mod 角色中英文名牌、阵亡灰化、红血满气超必杀闪烁、多席位独立 AI 版本徽章（`V2.7S/A/B/C` / `V1.5` / `V1.6`）、柔和地面阴影 (`F3`)、自适应 HDR 泛光 (`F2`) 与实时 68000 硬件判定框调试 (`F10`)；
  - **纯 Win64 DLL 架构（全包零自定义 `.exe`）**：`yyh_hd.dll` + `genesis_plus_gx_hd.dll` 直接托管于官方 PSF 签名的 `runtime/pythonw.exe`，零黑框、中文输入法底层免疫（`ImmAssociateContext`），并支持本地 MSVC 源码复现编译。

---

## 🧩 统一 Mods 扩展中心与角色工坊 (`character_studio/`)

- **高清扩展包规范（[`hd_packs/README.md`](hd_packs/README.md)）**：可按需导入社区 L3 舞台/头像包或 L4 高清角色图集包多包叠加，任意未覆盖层自动回退内置程序化 HD-2D（局内 `F7` 随时开关 L4 角色包）。
- **角色 Mod 规范（[`char_mods/README.md`](char_mods/README.md)）**：通过「🧩 Mods 扩展中心」导入原创 `.yyhchar` 角色包或原版技能魔改包，仅对已认证官方原版 ROM 执行纯内存软补丁（支持多槽位并发挂载）。
- **三大创作工坊（角色 / 高清 / 地图）**：在统一桌面客户端左侧栏一键懒启动，支持浏览器可视化编辑、Skill-Forge 68000 脚本、L4 赛璐璐重绘、2048×1024 双层视差天气地图与 `.agents/skills` AI Agent 协作接口。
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

*▲ 内置「本地对局回放库」：每局自动保存仅 ~13–35 KB，支持星标永久收藏、双击秒开 60fps 原声（或 HD-2D 高清 + `F10` 判定框调试）重放、一键定位分享文件*

</div>

- **自动静默留档，支持全 4 种模式**：超过 3 秒的对局（含 `1v1`、`2v2`、`1v3` 与 `4人混战`）均自动保存至本地 `replays/`（自动滚动保留最近 200 局，`★ 收藏` 移入 `replays/starred/` 永不清理）。
- **100% 本地零上传 + 一键定位复现**：所有 `.yyhrep.gz` 绝不联网上传；如实战遇 AI 异常，点击 **`定位文件`** 将约 20 KB 录像拖入 [GitHub Issue](https://github.com/hellojiaru/yyh-ai/issues/new) 即可 100% 帧精确复现并查看 AI Top-3 决策概率分布。

---

## 三步开打（无需 Python、无需独立显卡）

1. **下载并完整解压**：前往 [**官网高速直连 (yyh-ai.com)**](https://yyh-ai.com/#download) 或 [**GitHub Releases**](https://github.com/hellojiaru/yyh-ai/releases/latest) 下载 **`YYH-AI-v3.0.2-Windows-x64.zip`** 并**完整解压**到一个普通文件夹（**0 自定义 `.exe`、0 商业 ROM、0 预置存档、0 预置版权美术包**）。
2. **双击启动并导入自备 ROM（仅需一次）**：双击 **`运行启动器.bat`**（中文）或 **`Launch_YYH_AI.bat`**（英文），约 0.2 秒弹出图形启动器（右上角 `中文 | EN` 实时切换）。点顶部 **「选择 / 更换 ROM」** 导入您合法拥有的《魔强统一战》ROM（支持 `.md / .bin / .gen / .smd / .zip`）；首次冷启动自动生成 0 延迟缓存约 2–4 秒，此后每局 < 1 秒直达战斗。
3. **选模式 / 配手柄，点 `▶ 启动实战`！**：在上方切换 `1v1 / 2v2 / 1v3 / 4人混战` 或点一键 **「快捷组合」**，在 **「🎮 多人控制器配对与改键中心」** 中配对双键盘或 1~4 个手柄（插上即玩、支持中途热重载），点 **`▶ 启动实战`** 即可开打！

<div align="center">

![原生中文手柄改键与实时测试](docs/images/gamepad_dialog_screenshot.png)

*▲ 内置中文控制器改键与实时按键测试弹窗：支持双键盘零冲突 + 1~4 手柄热插拔、双预设一键套用与对战中实时热重载*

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
- **`F10` / `F11` / `F12`**：实时开关 **68000 硬件判定框调试**（经典 BizHawk 按 `H`） / 随时暂停或恢复 AI 接管 / 无损截图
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

### `v3.0.2` 可选 AI 引擎一览
| 画面徽章 | 定位 | 核心特点 |
| :---: | :--- | :--- |
| **`V3.0S` / `V3.0A` / `V3.0B` / `V3.0C`** | **v3.0 旗舰单局自适应纯净 1v1 AI** | 16 维「事不过三」单局自适应 · 禁用冲 B / 瞬发 22 / 换线守投 · 抗弹幕 & 错线秒归位 · 单线自愈 · 原生黄星摇醒 · CPU ONNX 仅 `~0.33 ms/步` |
| **`V1.5`** *（核心 `V5.0`）* | **多人乱斗团战专家** | 6M 参数多目标注意力架构，专为 `1v3`、`2v2`、`4人混战` 打造 |
| **`V1.6`** *（核心 `V6.4`）* | **无限制四流派 1v1 AI** | 保留完整旧版冲 B 压制与四流派自由切换（猛攻/控场/诡道/防反） |
| **`CP`** | **1994 游戏原版电脑** | 调用原版 ROM 内置电脑（`最高难度 / 困难 / 普通 / 简单`） |

### 已验证双盲战绩（原版 Genesis Plus GX 引擎全量盲测）
- **1v1 抗人类套路 & 抗远程特训（`V2.7`）**：
  - 6 大人类针对性压测原型（换线跳投 / 骗招对空 / 骗超杀 / 角落牵制 / 弹幕封锁 / 三段距离陷阱）：**`6/6 全部 100.0% 胜率`**；
  - 4 档全覆盖抗远程弹幕 & 桑原三段凌空刃特训（双线/单线）：**`V2.7S` 4/4 全 100.0%**、`V2.7A` `95.5%–100.0%`、`V2.7B` `90.9%–100.0%`；
  - `V2.7S` 对阵 1994 原版 Super CPU **`100.0%`**（均血差 `+187.8`），对阵未禁止冲 B 的旧版 `V6.4` **`61.8%`**（纯净规则反向胜出！），对阵纯净 `V6.4` **`93.2%`**。
- **1v3 最高难度电脑（`V5.0` / `V1.5`）**：未见阵容 **`145/165（87.9%）`** ｜ 未见随机种子 **`136/165（82.4%）`**（藏马 `30/30`、阵 `30/30` 双盲全胜）。
- **1v2 最高难度电脑（`V5.0` / `V1.5`）**：未见阵容 **`55/55（100.0%）`** ｜ 未见随机种子 **`95/99（96.0%）`**。

---

## 防作弊自证与技术边界

全部模拟器交互与回放桥代码（[`lua/play_vs_ai.lua`](lua/play_vs_ai.lua)、[`lua/bootstrap_states.lua`](lua/bootstrap_states.lua)）以及高清客户端源码（[`hd_client/`](hd_client/)）**100% 源码公开可独立审计**：
1. **战斗中零修改游戏数据**：绝不修改双方血量、灵力、坐标、眩晕值、受击框、无敌帧或攻击判定。
2. **100% 纯合法 6 键手柄输入**：AI 仅通过标准世嘉 6 键手柄接口输出操作（含原生黄星摇醒输入）。
3. **固定决策节拍（`4f`–`16f`）**：巅峰 4 帧（`~66.7ms`）决策一次，绝非 1 帧读招反制脚本。
4. **坦诚披露技术边界**：读取公开 68000 RAM 战局状态（RAM 状态强化学习）；仅开局瞬间写入选人/场次/4P 编排字节以 1 秒直达战斗；纯 CPU ONNX 推理单步仅 **`~0.24–0.81 ms`**。

---

## 🏆 全网人类高手踢馆名人堂（Hall of Fame）

> 原版最高难度电脑终究是 1994 年的逻辑，**欢迎全网魔强老炮、游聚与 Fightcade 大神前来挑战 `V2.7S 宗师` 或 `V1.6`！**

| 挑战者 ID | 主力角色 | 挑战档位（版本徽章） | FT10 比分（人 : AI） | 实战录像链接 |
| :--- | :---: | :---: | :---: | :--- |
| *虚位以待，欢迎成为第一位刻名者！* | — | `V2.7S 宗师` / `V1.6` | — | [提交你的挑战录像 Issue →](https://github.com/hellojiaru/yyh-ai/issues/new) |

**FT10 规则**：1v1 对战 `V2.7S` 或 `V1.6`，使用 🟢 **绿灯认证 ROM**（日版 `71CEAC6F` / 巴西官方 `FE3FB8EE` / 简中 `3AFFA6CC`），60fps 原速（高清 HD-2D 与 BizHawk 均可），保留顶部 AI 版本徽章，禁大赛公认卡死性恶性 Bug；上传完整录像并在 Issue 提交 `[Hall of Fame]`（强烈推荐附上 `.yyhrep.gz` 回放）！

---

## 主播 / UP 主 / 社区办赛免授权声明

欢迎主播、B 站 / 抖音 / YouTube 创作者与怀旧格斗社区**完全免费**使用 **`yyh-ai`** 游玩、直播、录屏、举办挑战赛或二次创作，只需注明来源 `GitHub: hellojiaru/yyh-ai`（B 站可 `@暴走的回车`）。严禁任何形式的商业售卖、付费网盘引流或捆绑商业 ROM 分发。

---

## 源码开放边界与非商业许可声明

| 模块 | 许可协议 | 说明 |
| :--- | :---: | :--- |
| 启动器、多人席位引擎、Mods 订阅解析、程序化 HD-2D 客户端源码（[`hd_client/src/`](hd_client/src/)）、Lua 防作弊回放桥、YYH Character Studio 角色工坊（[`character_studio/`](character_studio/)）、独立推理核（`core/yyh_infer.py`）与 Actor-only ONNX 权重 | **YYH-AI 非商业源码开放许可 v1.0**（[`LICENSE`](LICENSE)） | **全项目源码透明可审计、个人与非营利社区永久免费游玩/直播/创作/办赛**（原创 `.yyhchar` / `.yyhpack` / `.yyhrep.gz` 归作者所有）；**自 `v2.1.0`（commit `76e73f0` 之后）起严禁任何商用、第三方平台/大厅/盒子集成与换皮二次分发**（`v1.0.0`–`v2.0.0` 历史代码快照保留发布时许可，AI 权重自始非商用） |
| Genesis Plus GX 核心 DLL 与只读 VDP 钩子（[`hd_client/core_hook/`](hd_client/core_hook/)） | **Genesis Plus GX Non-Commercial** | 未改上游核心（`51348f6`）+ 只读导出钩子，附对应上游完整源码归档；详见 [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) |
| 随包附带的 BizHawk 2.11.1、SDL2、stb、Python 3.12、NumPy、Pillow、ONNX Runtime | **MIT / zlib / BSD / PSF / HPND** | 完整第三方版权与许可声明见 [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) |
| 强化学习训练框架与奖励工程代码 | **闭源 / 内部研究** | 私有训练代码 |
| 商业游戏 ROM / 存档 / 第三方 IP 衍生素材包 | **绝不包含** | 版权归 Treasure / SEGA / 富坚义博 / 集英社等权利方所有；详见 [IP 合规与架构白皮书](docs/IP_COMPLIANCE_AND_ARCHITECTURE_GUIDE.md) |

---

## 致谢与联系

- 致敬 **Treasure / SEGA** 在 1994 年缔造的跨时代四人格斗神作，致敬 Fightcade、游聚、B 站与全球《魔强统一战》玩家社区。
- 底层驱动：[**Genesis Plus GX**](https://github.com/ekeeke/Genesis-Plus-GX) · [**SDL2**](https://www.libsdl.org/) · [**stb**](https://github.com/nothings/stb) · [**BizHawk**](https://github.com/TASEmulators/BizHawk) · [**ONNX Runtime**](https://github.com/microsoft/onnxruntime) · [**Pillow**](https://python-pillow.org/)。
- **作者**：**暴走的回车 | Runaway Enter Key** — [B 站主页](https://space.bilibili.com/1650370) · YouTube `@asmrjourney-o1k` · X `@jarrett75079144`
- **QQ 开源技术交流群**：**幽游白书MD开源技术交流群**（群号：`958687155`）—— 欢迎 AI 对战交流、回放分享、Mods 与角色工坊创作及开源技术探讨（注：仅作开源技术与玩法交流，群内严禁分享商业游戏 ROM）
- **Bug 反馈 / 回放投稿 / 名人堂踢馆**：欢迎提交 [GitHub Issue](https://github.com/hellojiaru/yyh-ai/issues)！
