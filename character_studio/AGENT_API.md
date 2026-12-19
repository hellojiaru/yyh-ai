# YYH Character Studio v2.2 — Agent API 使用指南 (`/api/v1`)

角色工坊内置了一套**零鉴权、支持 CORS、自带 OpenAPI 3.1 规范的本地 REST API**，并严格遵循 **「零 ROM 改写 · 纯 Mod 导出 · 运行时内存热挂载 · 诚实分维验收」** 共创架构：
- 工坊**绝不修改原版 ROM、也绝不在磁盘生成任何修改版 `.md` 镜像**；
- 唯一对外导出产物是 **100% 原创无版权数据的 `.yyhchar` Mod 包**，仅在玩家运行已认证官方原版 ROM（日版 `71CEAC6F` / 巴西官方 `FE3FB8EE` / 认证中文 `3AFFA6CC`）时在易失性内存中动态热挂载；
- **v2.2 多轮共创基础设施**：支持内容版本指纹 `r{seq}-{hash8}` 与三方合并（同字段冲突返 HTTP 409 不丢草稿）、去重快照与一键回退为新版本、玩家试玩反馈持久化（`/review/feedback`）、动作前后对比（`/animations/{aid}/compare`）、统一任务引擎（`POST /api/v1/task/build`）、无 BizHawk/ffmpeg 原生核心场景验证（`POST /native-test`），以及导出草稿 / 安装试玩（`activate=False`） / 设为启用分离！

> **先选对最短路径（4 路线分流）**：
> - **只想给原版微调一招手感（5 分钟，0 画图）** → 在原版工程上局部改关键帧/判定，用 `/animations/{aid}/compare` 核对前后帧数与最早可防御时机；
> - **只想给原版换高清皮/性转/服装（10 分钟）** → 请转至 **高清工坊 (`19960`)**，导出 4×4 参考图重绘并用 `align_vanilla_geometry()` 与独立 `geometry_audit` 核验；
> - **想给原版 11 人加新招/改平衡（15 分钟，0 画图）** → 调用 `POST /api/v1/projects/from-vanilla`（`skill_mode="hybrid"`，新招槽默认关闭，按需启用）；
> - **从零原创全新角色（`.yyhchar`）** → 先给 2 个有取舍与反制的方案 + 5 动作小样，推荐 `clone_from="minimal_4slot"`（不强行凑 7 槽或 5 段）+ `preset="treasure_1994"`！

---

## 1. 服务发现入口（直接丢给你的 AI Agent）

启动统一启动器或角色工坊（默认监听 `http://127.0.0.1:19940`，若端口被占用会自动顺延）后：

- **Agent 创作指南（JSON）**：`GET http://127.0.0.1:19940/api/v1/agent-guide`
- **完整 OpenAPI 3.1 Schema**：`GET http://127.0.0.1:19940/api/v1/openapi.json`
- **统一任务引擎（`yyh-studio-task/1`）**：`POST http://127.0.0.1:19940/api/v1/task/build`

推荐直接在工坊「共创首页」填写本轮想改什么与保留什么后点「复制任务给 Agent」（自动区分本地 Agent / 无生图接力 / 纯网页聊天 AI）。

---

## 2. 核心接口速查

| 阶段 | 方法与路径 | 说明 |
| :--- | :--- | :--- |
| **工程管理** | `GET /api/v1/projects`<br>`POST /api/v1/projects`<br>`DELETE /api/v1/projects/{pid}` | 列出 / 新建（默认可克隆原创 `azure_fang`）/ 删除工程 |
| **档案与 HUD** | `PATCH /api/v1/projects/{pid}/profile`<br>`POST /api/v1/projects/{pid}/portrait`<br>`POST /api/v1/projects/{pid}/kanji` | 改名/眩晕阈值、导入 32×32 头像（支持本地 `file_path` 或 `png_b64`）、自动生成 32×16 点阵汉字名牌 |
| **4P 调色板** | `PUT /api/v1/projects/{pid}/palettes` | 设置 16 色 9-bit MD 调色板（`auto_generate_alt: true` 自动生成 HUD 安全 2P/3P/4P） |
| **精灵导入与规范化** | `POST /api/v1/projects/{pid}/frames/import`<br>`POST /api/v1/projects/{pid}/frames/batch-import`<br>`POST /api/v1/projects/{pid}/frames/import-sheet`<br>`POST /api/v1/projects/{pid}/frames/{name}/transform`<br>`POST /api/v1/projects/{pid}/frames/normalize-batch`<br>`POST /api/v1/projects/{pid}/frames/scale-all`<br>`PUT /api/v1/projects/{pid}/slots` | 单帧 / 批量 / 网格精灵表自动切片；**v2.1 新增 `preset="treasure_1994"`**（绿幕/洋红/纯色底 2px 去溢色 + 严锁 10+2 体表色禁沾 HUD 槽 `3..5` + 1px 去孤点 + `sel-out` 彩边 + 整表 `lock_scale=True` 同倍率防忽大忽小） |
| **动作与智能判定框** | `GET /api/v1/projects/{pid}/animations`<br>`PUT /api/v1/projects/{pid}/animations/{aid}`<br>`GET /api/v1/projects/{pid}/hitboxes`<br>`POST /api/v1/projects/{pid}/hitboxes/auto-fit`<br>`POST /api/v1/projects/{pid}/hitboxes/{hb_id}/auto-fit`<br>`PUT /api/v1/projects/{pid}/hitboxes/{hb_id}` | 读取全部真机核验动作与 181 槽判定表；像素驱动全自动四层判定框贴合 (`auto-fit`)，支持 `PATCH /physics` 与 `PATCH /native-moves`（原版魔改） |
| **Skill-Forge v2.1 & 特效** | `GET /api/v1/skill-forge/catalog`<br>`POST /api/v1/skill-forge/validate`<br>`PATCH /api/v1/projects/{pid}/skills`<br>`POST /api/v1/projects/{pid}/skills/{slot}/script`<br>`GET /api/v1/projects/{pid}/skills/lint`<br>`GET/PATCH /api/v1/projects/{pid}/fx` | **18 大 68000 机制原语 + 14 套王炸预设**（四向遥控召唤+吃龙 2× 攻霸体、三距可踢设置物+连锁天雷引爆、原生 `$A300` 弹刀当身+反波、前后遮挡双弹绕身、残影延迟射弹+原生换线、超蓄力对波、9 龙波、时停等）；安装当身预设自动补齐 `$A300` 防御框；6 项硬件静态 Linter 防坑 |
| **声音与配音** | `GET /api/v1/projects/{pid}/voices`<br>`POST /api/v1/projects/{pid}/voices/{slot}`<br>`POST /api/v1/projects/{pid}/voices/batch-import`<br>`PATCH /api/v1/projects/{pid}/voices/{slot}`<br>`POST /api/v1/projects/{pid}/voices/synth-defaults`<br>`GET /api/v1/projects/{pid}/voices/{slot}/audio.wav?mode=dpcm` | 8 轨真实 MD Z80 4-bit DPCM 语音银行（`0x002E0000`, 32KB, 8kHz）：导入任意 TTS/录音 WAV、自动去静音/变调/增益/裁切、试听 MD 实机音质或一键合成原创配音 |
| **协作版本与快照** | `GET /api/v1/projects/{pid}/revision`<br>`GET/POST /api/v1/projects/{pid}/snapshots`<br>`POST /api/v1/projects/{pid}/snapshots/{sid}/restore`<br>`GET/POST /api/v1/projects/{pid}/review/feedback`<br>`GET /api/v1/projects/{pid}/animations/{aid}/compare`<br>`POST /api/v1/task/build` | 内容版本指纹（读报告不升版）、三方自动合并（同字段冲突返 HTTP 409）、去重快照与恢复为新版本、试玩反馈跨轮留存、动画前后对比与统一任务生成 |
| **诚实分维验收** | `GET /api/v1/rom-status`<br>`GET /api/v1/projects/{pid}/quality-audit`<br>`GET /api/v1/projects/{pid}/validate`<br>`POST /api/v1/projects/{pid}/auto-acceptance`<br>`GET /api/v1/projects/{pid}/acceptance`<br>`POST /api/v1/projects/{pid}/native-test`<br>`POST /api/v1/projects/{pid}/bizhawk-test`<br>`POST /api/v1/projects/{pid}/record-showcase` | **v2.2 诚实分维验收**（独立输出 `technical` / `content` / `runtime` / `review` / `delivery`；缺后端或 `run_emulator=False` 绝不判 `ok=True`；空白/改名模板复检失败；支持纯内存 `native_libretro` 无 BizHawk/ffmpeg 跑场景） |
| **分层导出与安装** | `POST /api/v1/projects/{pid}/verify-mod`<br>`POST /api/v1/projects/{pid}/export-and-install`<br>`POST /api/v1/projects/{pid}/install-mod`<br>`GET /api/v1/projects/{pid}/export`<br>`POST /api/v1/projects/{pid}/playtest` | 纯内存差分校验（磁盘 0 字节改版 ROM）→ 单次候选包快照 SHA-256 严格一致；导出草稿 / 安装试玩（默认 `activate=False`） / 设为启用彼此独立 |

---

## 3. 零依赖 Python SDK 示例（`character_studio/studio_client.py`）

```python
from character_studio.studio_client import StudioClient

api = StudioClient("http://127.0.0.1:19940")

# 1. 使用「精简 4 招特色骨架」创建新角色（30f 自然步态，禁用凑数槽）
api.create_project("flame_blade", name="炎刃 (Flame Blade)", kanji="炎刃", clone_from="minimal_4slot")

# 2. 用 Treasure-1994 管线导入精灵表（绿幕/洋红 2px 去溢色 + 严锁 10+2 体表色 + 整表锁倍率防忽大忽小！）
# api.import_sprite_sheet("flame_blade", "E:/art/sheet_1.png", cols=4, rows=4, names=[...], preset="treasure_1994", lock_scale=True)
# api.import_portrait("flame_blade", "E:/art/portrait.png", add_treasure_border=True)

# 2b. 批量比例/居中归一化 + 全 181 槽像素驱动判定框自动贴合
api.normalize_frames("flame_blade")
api.autofit_hitboxes("flame_blade")

# 3. 挂载 Skill-Forge v2.1 王炸 68000 机制（跳出模板！）
api.install_skill_script("flame_blade", "ground_projectile", preset="kickable_stake_setup")
api.install_skill_script("flame_blade", "sky_strike", preset="stake_chain_detonate")
api.install_skill_script("flame_blade", "blink_clones", preset="true_parry_counter")
api.install_skill_script("flame_blade", "super_storm", preset="steerable_dragon_absorb")

# 4. 诚实分维验收 + 安装试玩（先不擅自切换玩家当前启用的 Mod，确认手感后再激活！）
acc = api.auto_acceptance("flame_blade")
assert acc["ok"] and acc["zero_rom_modified_on_disk"]
api.export_and_install("flame_blade", activate=False)
```

---

## 4. AI Agent 交付红线（v1.5 Quality Gate）

任何 AI Agent 在交付 `.yyhchar` Mod 给人类玩家之前，**必须**走完以下 5 步自动校准与体检，把人工返工压缩到“仅需微调个别手感细节”：

1. **全帧比例与中轴线归一化**：调用 `POST /frames/normalize-batch`（或在抽取阶段锁定统一缩放系数与 `X=56` 躯干中轴、`Y=78` 脚底基线），杜绝像举手/起跳帧突然缩水、或人物整体偏移中轴线的问题；
2. **181 槽像素驱动判定框贴合**：调用 `POST /hitboxes/auto-fit`，让推挤框、三段受击框、延伸肢体攻击框与防御框全部自动紧贴真实前景像素（并同步动画关键帧 `dx/dy` 绘制偏移）；
3. **量化体检 ≥ 85 分（A / S 级）**：调用 `GET /quality-audit`，确保 `ok=True`、`hard_errors=[]`、`avg_hurtbox_coverage >= 0.75`、`avg_pushbox_dx <= 6.0`、无严重体型异常帧；
4. **多模态视觉复检**：导出 `/render-sheet` 以及关键动作的 `/animations/{aid}/preview.png`（至少抽查 `#0 待机`、`#6 前跳`、`#19 蓄气`、`#128 5B`、`#130 5A` 和主力必杀技），肉眼确认人物比例统一、无脱靶框；
5. **实机纯内存冒烟**：调用 `/validate`（0 errors）、`/verify-mod`（磁盘 0 份改版 ROM）、`/smoke-test`（`crashed=False`、`z80_voice_frames>0`）后再导出 `.yyhchar`。
