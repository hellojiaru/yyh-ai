<div align="center">

# 幽游白书 · 魔强统一战 — 强化学习 AI · 公网回滚联机 · 三大创作工坊 (`yyh-ai v3.3.1`)

**面向 1994 世嘉 MD 经典神作《幽游白书：魔强统一战》（*Yu Yu Hakusho: Makyou Toitsusen* / 幽遊白書 魔強統一戦 / *Sunset Fighters*）的非官方免费开源增强平台 —— 集 V3.5 / V3.0 强化学习 AI、公网 60fps GGPO 回滚联机大厅、Electron 3.3 统一桌面端、零素材 OpenGL 3.3 高清引擎与三大 AI 创作工坊于一体**

*全 11 角色 · 全新 V3.5 巅峰冠军 AI + 保留经典 V3.0 四档纯净 AI (`4f/8f/12f/16f`) · 公网 60fps 回滚联机 (`lobby.yyh-ai.com`) · 角色/高清/地图三大内置工坊 v2.2 + `.agents/skills` · 原版菜单自动 AI 托管 · Ed25519 签名在线增量热更 · 纯 CPU 零显卡*

[![Official Site](https://img.shields.io/badge/官方网站-yyh--ai.com-22e6ff.svg)](https://yyh-ai.com)
[![Release](https://img.shields.io/badge/最新版本-v3.3.0-6366f1.svg)](https://github.com/hellojiaru/yyh-ai/releases/latest)
[![Rollback Netplay](https://img.shields.io/badge/公网联机-60fps%20GGPO%20已上线-10b981.svg)](#-公网-60fps-ggpo-回滚联机大厅lobbyyyh-aicom)
[![Renderer](https://img.shields.io/badge/高清引擎-OpenGL%203.3%20HD--2D%201.09ms-ec4899.svg)](#-零素材程序化高清-hd-2d-引擎opengl-33)
[![CPU Only](https://img.shields.io/badge/AI%20推理-纯%20CPU%20~0.92ms%20%40%2060fps-22c55e.svg)](#-ai-阵容v30-硬核实测战绩与防作弊边界)
[![Platform](https://img.shields.io/badge/系统支持-Windows%20x64%20%7C%20macOS%20Apple%20Silicon-0078D6.svg)](#-三步开打无需-python无需独立显卡)
[![ROM Support](https://img.shields.io/badge/ROM%20适配-日版%20%7C%20巴西官方%20%7C%20简中-f59e0b.svg)](#-关于游戏-rom原生满分适配日版巴西官方版与简体中文版)
[![License](https://img.shields.io/badge/开源协议-非商业源码开放%20v1.0-orange.svg)](LICENSE)
[![QQ Group](https://img.shields.io/badge/QQ%E4%BA%A4%E6%B5%81%E7%BE%A4-958687155-12B7F5.svg)](#-致谢与联系)

[**English**](README.md) · **简体中文** · [**官方网站 (`yyh-ai.com`)**](https://yyh-ai.com) · [**Windows 绿色版 (`v3.3.0`)**](https://updates.yyh-ai.com/releases/v3.3.0/YYH-AI-v3.3.0-Windows-x64.zip) · [**macOS Apple Silicon (`v3.3.0`)**](https://updates.yyh-ai.com/releases/v3.3.0/YYH-AI-v3.3.0-macOS-arm64.zip) · [**GitHub Releases**](https://github.com/hellojiaru/yyh-ai/releases/latest) · [**公网回滚联机**](#-公网-60fps-ggpo-回滚联机大厅lobbyyyh-aicom) · [**三大创作工坊**](#-统一模组中心与三大内置-ai-创作工坊) · [**实战视频**](#-精彩实战视频演示60fps-原版音效) · [**人类名人堂**](#-全网人类高手踢馆名人堂hall-of-fame) · [**B 站主页**](https://space.bilibili.com/1650370)

<br>

![YYH-AI 3.0 Electron 统一桌面客户端（中文实战大厅）](docs/images/launcher_screenshot.png)

*▲ **YYH-AI 3.3 统一桌面客户端（`v3.3.0` · Windows x64 / macOS Apple Silicon · 右上角 `中文 | EN` 实时切换）**：零版权素材实时解码本地 1994 原版 11 人头像与 8 大双层舞台（开启外置高清包免重启热切）、**四大自由编排模式**（`1v1 / 2v2 / 1v3 / 4人混战` + 任意席位人类/V3.5/V3.0 AI/原版电脑混搭）、**「🕹 原版菜单」AI 自动托管**、**公网 60fps 回滚联机**、左侧栏**三大独立创作工坊 v2.2** 与 **Ed25519 在线增量热更**。*

</div>

> **非官方与合规声明**：`yyh-ai` 是完全免费、非营利、开源透明的独立技术研究与社区项目，与 Treasure、SEGA、富坚义博、Studio Pierrot、集英社等任何权利方无任何关联。仓库与发行包**不含任何商业游戏 ROM、即时存档、版权美术/音频素材及自编译 `.exe`**，请导入您本人合法拥有的 1994 MD 原版 ROM 运行。完整合规红线详见 [`docs/IP_COMPLIANCE_AND_ARCHITECTURE_GUIDE.md`](docs/IP_COMPLIANCE_AND_ARCHITECTURE_GUIDE.md)。

---

## ✨ 3.3 里程碑全景（当前最新 `v3.3.0`）

> **公网基础设施已全面上线**：官方网站 **[https://yyh-ai.com](https://yyh-ai.com)**（国内免梯）· 公网联机大厅 **`https://lobby.yyh-ai.com`**（香港 BGP 中继 `relay-hk.yyh-ai.com:19991`）· Ed25519 增量热更源 **`https://updates.yyh-ai.com`**
>
> **`v3.3.1` V3.5 天梯巅峰版（132 档官方人机天梯 + 本地模型能力门控 · Windows x64 + macOS Apple Silicon）**（`v3.3.0` 老用户点顶栏版本号仅需 ~3.59 MB 一键增量热更，所有 `.onnx` 模型零重复下载）：
> - **👑 V3.5 巅峰 AI 正式登陆官方天梯（121 档旧分数零改动锚定）**：经 **1,518 局对称实测**锚定至既有天梯刻度，新增 11 位 V3.5 巅峰角色（全员均分 **1904.5 Elo** 站上 `S+ 魔强王者` 线，`V3.5·仙水 2074` / `V3.5·酎 2057` 登顶，对 V3.0S 胜率 **70.66%**，11/11 全角色反超）。
> - **🛡️ 智能模型能力门控与双模型热切换**：启动器实测本地是否存在 `models/v35_duel.onnx` 并向服务端声明 `supported_ai_models`，无 V3.5 模型的老客户端严格隔离绝不误匹配；本地天梯推理桥接按对手自动在 `V3.5` 与 `V3.0` 之间无缝切换。
>
> **`v3.3.0` 双旗舰里程碑版（V3.5 巅峰 AI + Mod 工坊 v2.2 共创版 · Windows x64 + macOS Apple Silicon）**（老用户点顶栏版本号即可一键 Ed25519 增量热更，未改动的大体积模型与核心零重复下载）：
> - **👑 全新旗舰 AI `V3.5 巅峰冠军`（保留经典 `V3.0S/A/B/C` 全档位）**：基于 1,064 局线上真人天梯录像（626 局纯真人对战）与 6.64 亿步集群强化训练，首次实现 **385/385 全项目防套路与局内动态适应 100% 满分**，全 11 角色均衡性创新高，对称双种子单挑击败经典 V3.0S **68.75% (+137 Elo)** 且 2P 席胜率反超 1P；独立零 PyTorch ONNX 模型 `models/v35_duel.onnx` 纯 CPU 推理仅 **~0.92 ms/步**，旧版 V3.0S/A/B/C 完整保留供随时切换。
> - **🛠️ Mod 三大工坊 v2.2「零门槛共创 + 诚实实机验收」**（快速上手见 [`character_studio/Mod-Studio-Quickstart.md`](character_studio/Mod-Studio-Quickstart.md)）：自然语言选招与统一共创任务引擎（覆盖本地 Agent / 无生图 / 纯网页 AI 三种模式）、三工坊跨进程写锁与三方合并防覆盖、「原版 / 上轮 / 当前」三版对比与可逆快照、共享判定框 CoW 防误伤，以及**零 BizHawk 纯 RAM 原生 68000 五维诚实实机验收**（编辑器伤害与实机扣血分离对照）。
> - **🌐 联机中继与桌面端加固**：修复 UDP 中继收到 `BYE` 后向已离场对端重放 `HELLO_ACK` 的僵尸握手问题；桌面端新增跨工坊安全草稿交接、Mod 安装即时刷新与自定义联机房 V3.5 巅峰 AI 支持。
>
> **`v3.2.0` 全平台双端里程碑版（Windows x64 + macOS Apple Silicon）**：
> - **首次原生登陆 macOS Apple Silicon（M1/M2/M3/M4）**：原生 ARM64 编译 `libgenesis_plus_gx_hd.dylib` + `libyyh_hd.dylib` + `libSDL2.dylib`，内置独立可重定位 Python 3.12 + ONNX Runtime 便携运行时，解压后双击 `Launch_YYH_AI_macOS.command` 即可开战（首次遇 Gatekeeper 拦截运行一次 `xattr -cr <目录>` 即可），并与 Windows x64 实现逐位一致的 64-bit WRAM 跨平台联机回滚。
> - **全面移除 BizHawk，统一轻量化原生 OpenGL 3.3 引擎**：彻底下线 45 MB 体积的旧版 BizHawk 依赖，HD-2D / Sony PVM CRT / 1994 原版像素三种画面模式全部由自研纯 DLL/dylib 引擎直出；Windows 绿色包进一步瘦身，同时支持桌面/根目录原生图标快捷方式。
> - **自定义联机房间大重构 & 最小化 Mod 同步**：支持任意 `1v1 / 2v2 / 1v3 / FFA` 多席位神经 AI + 1994 原版电脑混搭联机；客机按需分片拉取本局实际使用的角色/地图 Mod，零冗余传输；支持 `YS42` 原生像素皮肤覆盖层与全界面/三工坊中英双语 i18n。
> - **联机稳定性根治（告别对手早退卡死 & 后台匹配卡顿）**：修复对手提前退出后无限冻结（1.2–1.5s 优雅收尾 + 双语横幅 `对手已退出对局`）、过滤旧中继重放的 `HELLO_ACK` 续命幽灵帧、联机对战新增 `ESC` 2.5s 双按防误退确认，并关闭 Electron 后台节流 + 后端看门狗确保窗口最小化也能秒拉起匹配对局。

`v3.0` 是项目迄今最彻底的架构换代，全面重塑 AI、客户端、联机、Mod 生态与分发体验：

1. **🧠 全新 `V3.0` 单局「事不过三」深度自适应四档纯净 AI（`V3.0S / V3.0A / V3.0B / V3.0C`）**
   - 新增 **16 维局内战情记账本（`InRoundAdaptTracker` + Adapt-FiLM / Adapt-LoRA）**：仅基于人类可观测战局信号，在单局内动态识破对手的重复抓投、弹幕陷阱、反复跳入与连防僵局——实现 **`0.0` 错线空挥秒归位**、单线自动自愈、1994 原版 `0x01A28E` 硬件黄星摇醒与 4 大涌现分身（`全能纳什 / 破Boss反压 / 破防进攻 / 乱战奇袭`）。
   - 独立导出 Actor-only `models/v30_duel.onnx`（`11.76 MB`，纯 CPU 推理仅 **`~0.33 ms/步`**，352 组全组合对齐 PyTorch 最大 logit 误差 `2.59e-4`，局内记忆追踪器 `0.00e+00` 比特一致）。
2. **🖥️ 全新 Electron 3.0 统一桌面端 & 1994 原版像素实时解码**
   - 复用未修改官方数字签名 Electron 35 + PSF 签名 Python 3.12 + 纯 Win64 DLL 核心（**全包 0 自编译 `.exe`**）。
   - 首次启动直接从用户本地合规 ROM 实时解码 11 位原版斗士头像与 8 大双层视差舞台；在「模组中心」启用外置高清包后**免重启毫秒级热切换**。
3. **🌐 公网 60fps GGPO 回滚联机大厅（`lobby.yyh-ai.com`）**
   - 默认直连公网大厅与香港 BGP 低延迟 UDP 中继（`relay-hk.yyh-ai.com:19991`，实测均延迟 `~29 ms` / 跨网实战 RTT `~70 ms` / `1–2f` 无感回滚 / `0 Desync`），免注册、免端口映射、本地 Ed25519 免密建档；支持 **官方 1v1 天梯（真人 PvP + 121 档全分段天梯 AI 双向算分）** 与 **6 位邀请码好友房间**。
4. **🛠️ 内置三大 AI 创作工坊 + `.agents/skills` 一键复制 Agent 提示词**
   - 左侧栏懒启动独立隔离的 **角色工坊 v2.0**（`character_studio/`）、**高清工坊 v1.1**（`hd_studio/`）与 **地图工坊 v1.0**（`stage_studio/`）；顶栏一键 **「🤖 复制提示词」** 并随包内置全部 5 份 `.agents/skills/` 规范手册，粘贴给 Codex / Claude / Antigravity 即可端到端共创 Mod！
5. **🕹️ 1994 原版菜单全兼容 AI 托管 + 顶部 OSD & Ed25519 在线增量热更**
   - 底部 **「🕹 原版菜单」** 带着高清包、Mod 与自动 `V3.0` / `V1.5` AI 托管直进 1994 原版标题菜单（2v2 团体赛/锦标赛/连战/混战全自动托管，训练模式绝不劫持木桩，按 `F11` 随时切回原版电脑），并支持 64 槽 L4 GPU 2P–4P 异色动态重映射。
   - 点击顶栏版本号 **`v3.0.6`** 即可连接 **`https://updates.yyh-ai.com`**（Cloudflare 全球边缘缓存 + GitHub Releases 自动容灾），日常更新仅需 `~1–3 MB` 增量补丁，RFC 8032 Ed25519 离线验签、断点续传、异常自动回滚，绝不触碰本地 ROM、回放、设置与 Mod。

<details>
<summary><b>📜 展开查看历史版本里程碑（<code>v2.1.0</code> · <code>v2.0.0</code> · <code>v1.x</code>）</b></summary>

- **`v2.1.0`**：推出 `V2.7` 抗远程四档 AI、Character Studio v2.0 角色工坊（含 Skill-Forge 68000 与 5 项硬件静态防呆体检器）、HD-2D `F10` 实时 68000 硬件判定框调试（`0x01EBA4`）、对战中途改键热重载，并将全项目统一升级为非商业源码开放许可 v1.0（[`LICENSE`](LICENSE)）。（[观看 v2.1.0 60fps 演示](https://github.com/hellojiaru/yyh-ai/releases/download/v2.1.0/yyh_w4_readme_demo_60fps.mp4) · [B 站完整版](https://www.bilibili.com/video/BV1TLkYz8Erz/)）
- **`v2.0.0`**：确立 100% 版权合规零素材净空壳架构，发布自研 OpenGL 3.3 程序化高清引擎（`yyh_hd.dll`）、4 人全自由模式（`1v1 / 2v2 / 1v3 / 4人混战`）、统一 Mods 中心与初代角色工坊。
- **`v1.0.0`–`v1.2.0`**：全网首发 11 角色强化学习实战 AI（`V5.0` 1v3 团战专精与 `V6.4` 四流派大师）、60fps 零偏移 `.yyhrep.gz` 回放库、零预置存档冷启动，并完成日版 / 巴西官方版 *Sunset Fighters* / 模拟天下简体中文版全原生校验。

</details>

---

## 🌐 公网 60fps GGPO 回滚联机大厅（`lobby.yyh-ai.com`）

<div align="center">

![YYH-AI 3.0 公网 60fps 回滚联机大厅](docs/images/online_lobby_screenshot.png)

*▲ 公网 60fps 回滚联机大厅（`https://lobby.yyh-ai.com`）：11 位 1994 原版斗士头像直选、真人 PvP 天梯与 121 档天梯 AI 一键切换、实时 ELO 排行榜与好友自建房。*

</div>

- **零配置公网直连 + 香港 BGP 低延迟中继**：客户端出厂默认直连 **`https://lobby.yyh-ai.com`** 与香港 BGP UDP 中继 **`relay-hk.yyh-ai.com:19991`**——免账号注册、免路由器端口映射，全程仅交换手柄按键字节（**零 ROM / 零 Mod 文件传输**）。国内公网实测平均延迟 `~29 ms`、跨网实战 RTT `~70 ms`（`1–2f` 无感回滚），`110ms + 5%` 丢包压测 **`0 Desync`**。
- **官方 1v1 天梯排位（真人 PvP + 121 档全分段天梯 AI）**：
  - 自动生成本地 **Ed25519** 密钥免密建档并分配专属魔强称号；
  - 既可匹配全球真人进行 FT2 抢 2 排位（排队期间可开 AI 热身），也可随时一键挑战覆盖 **ELO `1000 → 1900+`** 的 **121 位全分段标定天梯 AI**（0ms 本地运行、胜负双向算分），彻底告别半夜排不到人或新手被劝退！
  - 官方天梯强制校验纯净日版 ROM（`71CEAC6F`），物理禁用玩家侧 AI 注入与玩法 Mod，每 30 帧比对双方 WRAM 共识哈希防改内存，局后自动做 4 帧机器人指纹审计。
- **好友自建房、观战与社区自建节点**：支持 6 位邀请码公开/密码房（`1v1 / 2v2 / 4人混战`）、低延迟实时观战、快捷对战短语及 Mod **SHA-256 哈希握手校验**（服务器绝不缓存或转发文件）；也支持基于开源 [`online_server/`](online_server/) 自建私人社区大厅。
- **客户端渲染完全解耦**：画面渲染与 68000 模拟彻底隔离——你可以开 1994 原版像素、对手开 OpenGL HD-2D 或外置 L4 高清包，同屏 60fps 丝滑同步零失步。

---

## 🧩 统一模组中心与三大内置 AI 创作工坊

<div align="center">

![YYH-AI 3.0 统一模组中心与三大内置工坊](docs/images/mods_hub_screenshot.png)

*▲ 统一模组中心（`v3.0.6`）：出厂 0 内置版权高清包；顶部三大工坊懒启动卡片 + **一键复制 Agent 提示词**，下方统一开关原创角色、13 KB 纯 JSON 原版技能魔改、地图 Mod 与社区订阅源。*

<br>

<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/images/studio_character_screenshot.webp" alt="YYH Character Studio v2.0 — 100% 原创角色岑弦" />
      <br>
      <sub><b>角色工坊 Character Studio v2.0</b>（<code>character_studio/</code>）：100% 原创格斗家「岑弦」（体检 100/100 S、181 槽像素自动贴合判定框、128KB 瓦片计量、Skill-Forge 68000 与 8 轨日语 Z80 语音）。</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/images/studio_stage_screenshot.webp" alt="YYH Stage Studio v1.0 — 100% 原创赛博霓虹天台" />
      <br>
      <sub><b>地图工坊 Stage Studio v1.0</b>（<code>stage_studio/</code>）：100% 原创「赛博霓虹 · 摩天楼天台」（2048×1024 无缝双层视差、60fps OpenGL 细雨着色器、无代码 68000 WRAM 机关与循环 WAV BGM）。</sub>
    </td>
  </tr>
</table>

</div>

- **角色工坊（[`character_studio/`](character_studio/) v2.0 · [`char_mods/README.md`](char_mods/README.md)）**：
  - **原创角色 + 零画图 `10–14 KB` 纯 JSON 原版技能魔改双工作流**：既可从零打造带 8 轨原创 Z80 DPCM 语音的 16-bit 像素新角色，也可在 `hybrid` 零美术模式下用 **Skill-Forge 68000** 积木脚本（灵光镜弹反、长按蓄力磨防对波、全屏时停超杀、当身反击、多槽不冲突弹幕、瞬移绕背）10 分钟给原版 11 人魔改神仙技能，过 5 项硬件静态体检，仅纯内存软补丁挂载（**绝不修改硬盘原 ROM，0 字节原版数据打包**）。
  - 随包附带 **6 份 100% 原创 / 纯 JSON 零素材示例**：`cen_xian.yyhchar`（岑弦）、`lu_zhao.yyhchar`（芦照）、`azure_fang.yyhchar`（苍锋）、`crimson_fist.yyhchar`（赤炎拳圣），以及纯 JSON 技能魔改 `mod_yusuke_awakened.yyhchar`（`12.9 KB`）与 `mod_toguro_100pct.yyhchar`（`10.7 KB`）。
- **高清工坊（[`hd_studio/`](hd_studio/) v1.1 · [`hd_packs/README.md`](hd_packs/README.md)）**：
  - 同时面向原版 11 人与任意自定义 `.yyhchar` 角色制作 L3 舞台/头像与 L4 赛璐璐高清包（`.yyhpack`）：支持 4×4 参考网格导出、护白智能整图切片、洋葱皮脚底对齐、**1P 绘制即可实时 GPU 派生 2P–4P 异色皮**与单角色轻量增量补丁（局内 `Ctrl+F7` 免重启热重载）。
- **地图工坊（[`stage_studio/`](stage_studio/) v1.0 · [`stage_mods/README.md`](stage_mods/README.md)）**：
  - 制作 100% 原创 `2048×1024` 无缝双层视差竞技场（`.yyhstage`）：内置一键水平无缝融合与抠除天空、60fps OpenGL 实时天气着色器（细雨 / 火山余烬 / 落樱 / 飞雪 / 雷暴）、无代码 68000 WRAM 实时地形机关（灼烧带 / 灵泉回血 / 低重力）与循环 PCM WAV BGM。
- **内置 AI Agent 协作规范（[`.agents/skills/`](.agents/skills/)）**：在模组中心或任一工坊顶栏点击 **「🤖 复制提示词」**，即可直接唤醒 Codex / Claude Code / Antigravity / Cursor 按随包附带的 5 份规范手册端到端共创与实机验收。创作者实战手册详见 [`docs/角色工坊社区共创指南.md`](docs/%E8%A7%92%E8%89%B2%E5%B7%A5%E5%9D%8A%E7%A4%BE%E5%8C%BA%E5%85%B1%E5%88%9B%E6%8C%87%E5%8D%97.md)。
- **社区订阅源（出厂零预设空壳）**：支持粘贴 GameBanana 页面链接、社区开放 `feed.json` 或压缩包直链，一键浏览、MD5/SHA-256 校验、拦截可执行文件/商业 ROM 并自动安装启用。

---

## 🎨 零素材程序化高清 HD-2D 引擎（OpenGL 3.3）

在 100% 保留 1994 世嘉 MD 原版物理、受击框、帧数据与立体声 FM 音乐的前提下，源码全公开的 **C11 + OpenGL 3.3 客户端（[`hd_client/`](hd_client/)）** 在单机、联机与回放中默认以 **100% 零外置版权素材的纯 GPU 程序化管线** 运行：

<div align="center">

![内置零素材程序化 HD-2D 与 1994 原版实时对比](docs/images/hd2d_compare_screenshot.png)

*▲ 实机 60fps OpenGL 3.3 零素材程序化高清直出（单帧总耗时仅 `1.09 ms` / GPU 仅 `0.74 ms`）：左为 1994 原版 320×192 像素，右为内置零素材程序化 HD-2D（实时反抖动 `xBRZ-4x` 双层舞台 + `F6` 赛璐珞高清人物 + 程序化 4× 矢量 HUD & 实时 ROM 解码 4× 头像 + 柔和地面阴影）。*

</div>

- **只读原子 VDP 扫描线钩子（[`hd_client/core_hook/yyh_vdp_export.c`](hd_client/core_hook/yyh_vdp_export.c)）**：零侵入上游核心逻辑，实时分拆双卷轴背景、精灵与 HUD —— 实时反抖动 `xBRZ-4x` 舞台、`F6` 2-Pass 赛璐珞动画人物（0 闪烁）、全模式程序化矢量 HUD（含 `V3.0S/A/B/C` / `V1.5` / `V1.6` 徽章与 Mod 中文名牌）、`F2` HDR 泛光、`F3` 脚底软阴影、**`F10` 实时 68000 硬件判定框调试**（`攻 ATK / 防 GRD / 受 HRT / 推 PSH`，严格校准至 `0x01EBA4`）以及 **64 槽 L4 GPU 2P–4P 动态异色重映射**（`F7` 随时开关外置 L4 包）。
- **纯 Win64 DLL 架构（全包零自定义 `.exe`）**：`yyh_hd.dll` + `genesis_plus_gx_hd.dll` 托管于官方 PSF 签名 `runtime/pythonw.exe`，搭配未修改官方数字签名 Electron 35——零黑框、Win32 底层解除中文输入法拦截，并支持本地 MSVC 复现编译。

---

## 🎬 精彩实战视频演示（60fps 原版音效）

> **🔥 前往官网 [yyh-ai.com/#ai](https://yyh-ai.com/#ai) 观看全新 V3.0 60fps 互动实战剧场** —— 收录 **`V3.0S` 幽助 vs 飞影**（36 次空战交锋 0 脏招）、**`V3.0S` 酎 vs 桑原**（单局 5 发超杀 38 HP 残血绝杀）、**`V3.0S` 单线幽助 vs 100% 户愚吕弟**（9 HP 丝血翻盘），以及 **100% 原创双角色「岑弦 vs 芦照」80 秒含日语 Z80 配音完整决斗**！
>
> 下方为 GitHub 原生内嵌的 60fps 立体声实机录像（直接点击播放，记得开声音）：

### 1. 一打三最高难度电脑名局（`V5.0` / `V1.5` 独立多人战神）

**▶ 名局 1：幻海 (`V5.0`) 1v3 灵光清场（45.9s）** — 对阵 幽助 + 户愚吕兄 + 幻海 · **3/3 全歼（余血 92）** · 4 发超必杀 · 8 次 AOE 清场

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

![YYH-AI 3.0 本地帧精确对局回放库](docs/images/replay_library_screenshot.png)

*▲ 内置「对局回放库」（`v3.0.6`）：全模式每局自动留档仅 ~13–35 KB，支持星标永久收藏、一键 60fps 原声/HD-2D + `F10` 判定框零偏差重播与一键定位分享文件。*

</div>

- **自动静默留档、100% 本地零上传**：所有超过 3 秒的对局（`1v1 / 2v2 / 1v3 / 4人混战`）自动保存至本地 `replays/`（滚动保留最近 200 局，`★ 收藏` 移入 `replays/starred/` 永不清理）。如遇异常，将约 20 KB 的 `.yyhrep.gz` 拖入 [GitHub Issue](https://github.com/hellojiaru/yyh-ai/issues/new) 即可 100% 帧精确复现并核查 AI Top-3 决策概率。

---

## 🚀 三步开打（无需 Python、无需独立显卡）

1. **下载并完整解压**：前往 [**官网高速直连（国内免梯 · `207 MB`）**](https://updates.yyh-ai.com/releases/v3.0.6/YYH-AI-v3.0.6-Windows-x64.zip)、[**官方网站 (`yyh-ai.com`)**](https://yyh-ai.com/#download) 或 [**GitHub Releases**](https://github.com/hellojiaru/yyh-ai/releases/latest) 下载 **`YYH-AI-v3.0.6-Windows-x64.zip`** 并**完整解压**到普通目录（**0 自定义 `.exe`、0 商业 ROM、0 预置存档、0 预置版权美术包**）。
   - *已在用 `v3.0.0`–`v3.0.5`？* 直接点击客户端左上角版本号，通过 **`3.09 MB`** Ed25519 签名增量热更秒升 `v3.0.6`，绝不覆盖 ROM、回放、设置与 Mod！
2. **双击启动并导入自备 ROM（仅需一次）**：双击 **`运行启动器.bat`**（中文）或 **`Launch_YYH_AI.bat`**（英文），右上角随时实时切换 **`中文 | EN`**。点顶部 **「更换 ROM」** 导入您合法拥有的《魔强统一战》ROM（支持 `.md / .bin / .gen / .smd / .zip`），原 ROM 只读永不修改。
3. **单机练招、公网排位或进工坊造 Mod**：在「实战大厅」自由编排 `1v1 / 2v2 / 1v3 / 4人混战`（或点 **「🕹 原版菜单」**），在「控制器」配对双键盘与 1~4 手柄，点左侧 **「🌐 联机天梯」** 匹配公网回滚排位或好友房，或在左侧栏启动**三大内置创作工坊**！

<div align="center">

![YYH-AI 3.0 多人控制器配对与改键中心](docs/images/gamepad_dialog_screenshot.png)

*▲ 内置 SEGA Team Player 4P 控制器配对与可视化 6 键改键中心：双键盘物理隔离零冲突 + 1~4 手柄热插拔捕获、快捷预设一键套用与对战中途实时热重载。*

</div>

<details>
<summary><b>🎮 展开查看默认双键盘 / 手柄键位与全部实战热键</b></summary>

| 动作 | 键盘 1（默认 1P） | 键盘 2（默认 2P） | Xbox / PS 手柄（即插即用） |
| :--- | :---: | :---: | :---: |
| 移动 / 跳跃 | `W / S / A / D` | `↑ / ↓ / ← / →` | 十字键 / 左摇杆 |
| 轻攻 / 必杀 (`A`) | `J` | `小键盘 1` | `X` / 方块 |
| 重攻 / 长按聚气 (`B`) | `K` | `小键盘 2` | `A` / 叉 |
| 灵气防御 (`C`) | `L` | `小键盘 3` | `Y` / 三角 |
| 后撤 (`X`) / 换线 (`Y`) / 前冲 (`Z`) | `U / I / O` | `小键盘 4 / 5 / 6` | `B` / `LB` / `RB` |
| 暂停 / 确认 (`Start`) | `Enter` | `小键盘 0` | `Start` / `Options` |

**实战中热键（HD-2D 客户端）**：`F1` 实时切换 `HD-2D 高清` / `CRT 扫描线` / `1994 原版像素` · `F2` HDR 泛光 · `F3` 脚底软阴影 · `F4` 矢量 HUD · `F5` 原阵容极速重开 · `F6` 赛璐珞人物 / 锐利像素 · `F7` 开关外置 L4 角色包（`Ctrl+F7` 热重载工坊高清包/地图） · `F9` 随机换将换图 · `F10` 实时开关 **68000 硬件判定框调试**（经典 BizHawk 按 `H`） · `F11` 暂停/恢复 AI 接管 · `F12` 无损 PNG 截图 · `Alt+Enter` 全屏切换（回放中 `Space` 暂停/继续）。

</details>

---

## 💾 关于游戏 ROM（原生满分适配日版、巴西官方版与简体中文版）

本仓库与发行包**不包含、也不提供任何商业游戏 ROM 下载链接**，请使用您合法拥有的卡带镜像：

| 状态指示 | 适配版本 | 精确体积 | CRC32 校验码 | 实测结论 |
| :---: | :--- | :---: | :---: | :--- |
| 🟢 **绿灯认证** | **日版原版**（1994 SEGA · No-Intro：`Yu Yu Hakusho - Makyou Toitsusen (Japan)`） | `3,145,728 bytes` | `71CEAC6F` | **100% 原生满血适配**（官方天梯 & 名人堂认证 · 60Hz NTSC · 支持角色 Mod 软补丁） |
| 🟢 **绿灯认证** | **巴西官方版《Sunset Fighters》**（1999 Tec Toy · No-Intro：`Yuu Yuu Hakusho - Sunset Fighters (Brazil)`） | `3,145,728 bytes` | `FE3FB8EE` | **100% 战斗引擎原生适配**（2.25 MB 核心引擎 0 字节差异 · 60Hz NTSC · 支持角色 Mod） |
| 🟢 **绿灯认证** | **模拟天下简体中文版（2002）**（`.smd` 自动解交错） | `3,145,728 bytes` | `3AFFA6CC` | **100% 原生满血适配**（2.32 MB 战斗引擎 0 字节差异 · 中日跨 ROM 回放零偏移互通） |
| 🟡 **黄灯兼容** | 其它民间汉化版 / 英化版 / 改版 ROM | — | — | 直接放行可玩（如改版变动开场菜单可在「系统指南」开手动进局；官方天梯与角色 Mod 仅限 🟢 绿灯原版） |

---

## 🤖 AI 阵容、V3.0 硬核实测战绩与防作弊边界

### `v3.0.6` 可选 AI 引擎一览
| 画面徽章 | 定位 | 核心特点 |
| :---: | :--- | :--- |
| **`V3.0S` / `V3.0A` / `V3.0B` / `V3.0C`** | **v3.0 旗舰单局自适应纯净 1v1 AI** | 16 维「事不过三」单局自适应 · 4 大涌现生态位分身（全能纳什 / 破Boss反压 / 破防进攻 / 乱战奇袭）· 禁用冲 B / 瞬发 `22` / 换线守投 · 错线秒归位 & 单线自愈 · 原生黄星摇醒 · `models/v30_duel.onnx`（`11.76 MB`，纯 CPU 仅 `~0.33 ms/步`） |
| **`V1.5`** *（核心 `V5.0`）* | **多人乱斗团战专家** | 6M 参数多目标注意力架构，专为 `1v3`、`2v2`、`4人混战` 打造（`models/v50_crowd.onnx`，`~0.81 ms/步`） |
| **`V1.6`** *（核心 `V6.4`）* | **无限制四流派 1v1 AI** | 保留完整旧版冲 B 压制与四流派自由切换（猛攻/控场/诡道/防反，`models/v64_styles.onnx`，`~0.34 ms/步`） |
| **`CP`** | **1994 游戏原版电脑** | 调用原版 ROM 内置电脑（`最高难度 / 困难 / 普通 / 简单`） |

### 已验证双盲战绩（原生 Genesis Plus GX 68000 核心盲测）
- **V3.0 单局自适应 1v1 旗舰战力（`models/v30_duel.onnx`）**：
  - **`V3.0S`（4f 宗师）**：正面击败 `V2.8` **`62.7%`（均血差 `+27.6 HP`）**；超杀实中率飙升至 **`81%–86%`**；**`0.0` 错线空挥**；**`8/8（100.0%）`** 人类压测针对性套路全胜；
  - **`V3.0A`（8f 高手 · 推荐试打）**：经 2.0h 元适应/抗远程/陷阱蒸馏后，局中变招吃招率骤降 **`60%`**，单线抗三段凌空刃 **`100%`**；
  - **`V3.0B`（12f 进阶）**：对 `V6.4` 纯净版 **`63.6%`**；**`V3.0C`（16f 休闲）**：对原版最高难度电脑 **`88.6%`**，抗远程与单线抗凌空刃全 **`100%`**；
  - **公网天梯 121 档 AI 梯度池**：覆盖 **ELO `1000`（原版 SUPER 基准）→ `1900+`（`V3.0S` 巅峰）**，平滑填平萌新到宗师的每一级台阶；
  - **零 PyTorch 纯 CPU 对齐**：352 组全组合与 PyTorch 最大 logit 误差 `2.59e-4`，[`core/yyh_infer.py`](core/yyh_infer.py) 中 `InRoundAdaptTracker` `0.00e+00` 比特一致。
- **1v3 与 1v2 最高难度电脑（`V5.0` / `V1.5`）**：1v3 未见阵容 **`145/165（87.9%）`**（藏马 `30/30`、阵 `30/30` 全胜）｜ 1v2 未见阵容 **`55/55（100.0%）`**。

### 防作弊自证与技术边界
全部模拟器接口与回放/联机代码（[`hd_client/`](hd_client/)、[`lua/play_vs_ai.lua`](lua/play_vs_ai.lua)、[`core/yyh_infer.py`](core/yyh_infer.py)、[`online_server/`](online_server/)）**100% 源码公开可独立审计**：
1. **战斗中零修改游戏数据**：绝不修改双方血量、灵力、坐标、眩晕值、受击框、无敌帧或攻击判定。
2. **100% 纯合法 6 键手柄输入**：AI 仅通过标准世嘉 6 键手柄状态输出操作（含原生 `0x01A28E` 黄星摇醒输入）。
3. **固定人类级决策节拍（`4f`–`16f`）**：巅峰每 4 帧（`~66.7ms`）决策一次（`V3.0A/B/C` 立回为 `8f/12f/16f`），绝非 1 帧读招反制脚本。
4. **坦诚披露技术边界**：读取公开 68000 RAM 战局状态（RAM 状态强化学习）；仅开局瞬间写入选人/场次/4P 编排字节以跳过菜单；纯 CPU ONNX 推理单步仅 **`~0.33–0.81 ms`**。

---

## 🏆 全网人类高手踢馆名人堂（Hall of Fame）

> 原版最高难度电脑终究是 1994 年的逻辑，**欢迎全网魔强老炮、游聚与 Fightcade 大神前来挑战 `V3.0S 宗师` FT10 或 11 连战一命通关（1CC）！**

| 挑战者 ID | 主力角色 | 挑战档位（版本徽章） | 战绩（人 : AI） | 实战录像链接 |
| :--- | :---: | :---: | :---: | :--- |
| *虚位以待，欢迎成为第一位刻名者！* | — | `V3.0S 宗师` / `V1.6` | — | [提交你的挑战录像 Issue →](https://github.com/hellojiaru/yyh-ai/issues/new) |

**挑战规则**：1v1 对战 `V3.0S` 或 `V1.6`（FT10 抢 10 或 11 角色连战 1CC），使用 🟢 **绿灯认证 ROM**（日版 `71CEAC6F` / 巴西官方 `FE3FB8EE` / 简中 `3AFFA6CC`），60fps 原速（高清 HD-2D 与 BizHawk 均可），保留顶部 AI 版本徽章，禁大赛公认卡死性恶性 Bug；上传完整录像并在 Issue 提交 `[Hall of Fame]`（强烈推荐附上 `.yyhrep.gz` 回放）！

---

## 🎥 主播 / UP 主 / 社区办赛免授权声明

欢迎主播、B 站 / 抖音 / YouTube 创作者与怀旧格斗社区**完全免费**使用 **`yyh-ai`** 游玩、直播、录屏、举办挑战赛或二次创作，只需注明来源 `GitHub: hellojiaru/yyh-ai` 或 `yyh-ai.com`（B 站可 `@暴走的回车`）。严禁任何形式的商业售卖、付费网盘引流或捆绑商业 ROM 分发。

---

## ⚖️ 源码开放边界与非商业许可声明

| 模块 | 许可协议 | 说明 |
| :--- | :---: | :--- |
| Electron 3.0 统一客户端（[`electron_client/`](electron_client/)）、本地后端 / 多人席位 / 增量热更（[`scripts/`](scripts/)）、程序化 HD-2D 客户端（[`hd_client/src/`](hd_client/src/)）、公网回滚联机服务端（[`online_server/`](online_server/)）、三大创作工坊（[`character_studio/`](character_studio/)、[`hd_studio/`](hd_studio/)、[`stage_studio/`](stage_studio/)）、[`.agents/skills/`](.agents/skills/)、Lua 桥、推理核（`core/yyh_infer.py`）与 Actor-only ONNX 权重 | **YYH-AI 非商业源码开放许可 v1.0**（[`LICENSE`](LICENSE)） | **全项目源码透明可审计、个人与非营利社区永久免费游玩/直播/创作/办赛**（创作者拥有原创 `.yyhchar` / `.yyhstage` / `.yyhpack` / `.yyhrep.gz` 的 100% 版权）；**自 `v2.1.0`（commit `76e73f0` 之后）起严禁任何商用、第三方平台/大厅/盒子集成与换皮二次分发**（`v1.0.0`–`v2.0.0` 历史代码快照保留发布时许可，AI 权重自始非商用） |
| Genesis Plus GX 核心 DLL 与只读 VDP/手柄/音效钩子（[`hd_client/core_hook/`](hd_client/core_hook/)） | **Genesis Plus GX Non-Commercial** | 未改上游核心（`51348f6`）+ 钩子，每次 Release 附对应上游完整源码归档；详见 [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) |
| 随包附带的未修改官方 Electron 35、BizHawk 2.11.1、SDL2、stb、Python 3.12、NumPy、Pillow、ONNX Runtime | **MIT / zlib / BSD / PSF / HPND** | 完整第三方版权与许可声明见 [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) |
| 强化学习训练框架与奖励工程代码 | **闭源 / 内部研究** | 私有训练代码 |
| 商业游戏 ROM / 存档 / 第三方 IP 衍生素材包 | **绝不包含** | 版权归 Treasure / SEGA / 富坚义博 / Studio Pierrot / 集英社等权利方所有；详见 [IP 合规与架构白皮书](docs/IP_COMPLIANCE_AND_ARCHITECTURE_GUIDE.md) |

---

## 🙏 致谢与联系

- 致敬 **Treasure / SEGA** 在 1994 年缔造的跨时代四人格斗神作，致敬 Fightcade、游聚、B 站与全球《魔强统一战》玩家社区。
- 底层驱动：[**Genesis Plus GX**](https://github.com/ekeeke/Genesis-Plus-GX) · [**Electron**](https://www.electronjs.org/) · [**SDL2**](https://www.libsdl.org/) · [**stb**](https://github.com/nothings/stb) · [**BizHawk**](https://github.com/TASEmulators/BizHawk) · [**ONNX Runtime**](https://github.com/microsoft/onnxruntime) · [**Pillow**](https://python-pillow.org/)。
- **官方网站**：[https://yyh-ai.com](https://yyh-ai.com) · **作者**：**暴走的回车 | Runaway Enter Key** — [B 站主页](https://space.bilibili.com/1650370) · YouTube `@asmrjourney-o1k` · X `@jarrett75079144`
- **QQ 开源技术交流群**：**幽游白书MD开源技术交流群**（群号：`958687155`）—— 欢迎 AI 对战交流、联机约战、回放分享、三大工坊 Mod 创作及开源技术探讨（注：群内严禁分享商业游戏 ROM）。
- **Bug 反馈 / 回放投稿 / 名人堂踢馆**：欢迎提交 [GitHub Issue](https://github.com/hellojiaru/yyh-ai/issues)！
