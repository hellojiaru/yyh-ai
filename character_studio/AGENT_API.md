# YYH Character Studio — Agent API 使用指南 (`/api/v1`)

角色工坊内置了一套**零鉴权、支持 CORS、自带 OpenAPI 3.1 规范的本地 REST API**，并严格遵循 **「零 ROM 改写 · 纯 Mod 导出 · 运行时内存热挂载」** 合规架构：
- 工坊**绝不修改原版 ROM、也绝不在磁盘生成任何修改版 `.md` 镜像**；
- 唯一对外导出产物是 **100% 原创无版权数据的 `.yyhchar` Mod 包**，仅在玩家运行已认证官方原版 ROM（日版 `71CEAC6F` / 巴西官方 `FE3FB8EE` / 认证中文 `3AFFA6CC`）时在易失性内存中动态热挂载。

方便社区玩家直接让 **AI Agent（Claude Code / Codex / Antigravity / Cursor / 自定义 Python Agent）** 自动完成「立绘与精灵帧导入 → 调色板量化 → 帧数与判定框微调 → 必杀技配置 → 8 轨配音导入 → 视觉自检 → 纯内存实机冒烟校验 → 导出 `.yyhchar` / 安装至主启动器 `char_mods/`」。

---

## 1. 服务发现入口（直接丢给你的 AI Agent）

启动 `启动_角色工坊.bat`（默认监听 `http://127.0.0.1:19940`，若端口被占用会自动顺延并打印实际端口）后：

- **Agent 创作指南（JSON）**：`GET http://127.0.0.1:19940/api/v1/agent-guide`
- **完整 OpenAPI 3.1 Schema**：`GET http://127.0.0.1:19940/api/v1/openapi.json`

只需把下面这段提示词发给任意支持终端/HTTP 工具的 Agent 即可开干：

> 请先调用 `GET http://127.0.0.1:19940/api/v1/agent-guide` 和 `openapi.json` 阅读角色工坊规范，基于官方原创模板 `azure_fang` 创建一个名为「赤焰拳圣」的新角色，导入我提供的精灵图，调整 5B/5A 判定框和 7 大必杀技参数，调用 `/validate`、`/render-sheet`、`/build` 和 `/smoke-test` 完成真机验收。

---

## 2. 核心接口速查

| 阶段 | 方法与路径 | 说明 |
| :--- | :--- | :--- |
| **工程管理** | `GET /api/v1/projects`<br>`POST /api/v1/projects`<br>`DELETE /api/v1/projects/{pid}` | 列出 / 新建（默认可克隆原创 `azure_fang`）/ 删除工程 |
| **档案与 HUD** | `PATCH /api/v1/projects/{pid}/profile`<br>`POST /api/v1/projects/{pid}/portrait`<br>`POST /api/v1/projects/{pid}/kanji` | 改名/眩晕阈值、导入 32×32 头像（支持本地 `file_path` 或 `png_b64`）、自动生成 32×16 点阵汉字名牌 |
| **4P 调色板** | `PUT /api/v1/projects/{pid}/palettes` | 设置 16 色 9-bit MD 调色板（`auto_generate_alt: true` 自动生成 HUD 安全 2P/3P/4P） |
| **精灵导入** | `POST /api/v1/projects/{pid}/frames/import`<br>`POST /api/v1/projects/{pid}/frames/batch-import`<br>`POST /api/v1/projects/{pid}/frames/import-sheet`<br>`PUT /api/v1/projects/{pid}/slots` | 单帧 / 批量 / **网格精灵表自动切片**（支持 `file_path` 直接读盘、自动去绿幕、自动脚底贴齐 `Y=78`、自动压至 `≤56t`） |
| **动作与判定框** | `GET /api/v1/projects/{pid}/animations`<br>`PUT /api/v1/projects/{pid}/animations/{aid}`<br>`PUT /api/v1/projects/{pid}/hitboxes/{hb_id}` | 读取全部真机核验动作与帧数表、细粒度改单招关键帧与四层碰撞框/伤害 |
| **必杀技积木** | `PATCH /api/v1/projects/{pid}/skills` | 零汇编微调 7 大必杀技速度/角度/伤害/分身延迟/回血量 |
| **声音与配音** | `GET /api/v1/projects/{pid}/voices`<br>`POST /api/v1/projects/{pid}/voices/{slot}`<br>`POST /api/v1/projects/{pid}/voices/batch-import`<br>`PATCH /api/v1/projects/{pid}/voices/{slot}`<br>`POST /api/v1/projects/{pid}/voices/synth-defaults`<br>`GET /api/v1/projects/{pid}/voices/{slot}/audio.wav?mode=dpcm` | 8 轨真实 MD Z80 4-bit DPCM 语音银行（`0x002E0000`, 32KB, 8kHz）：导入任意 TTS/录音 WAV（支持本地 `file_path` 或 `wav_b64`）、自动去静音/变调/增益/裁切、试听 MD 实机音质或一键合成原创配音 |
| **质检与视觉反馈** | `GET /api/v1/rom-status`<br>`GET /api/v1/projects/{pid}/validate`<br>`GET /api/v1/projects/{pid}/render-sheet`<br>`GET /api/v1/projects/{pid}/animations/{aid}/preview.png` | 官方原版 ROM 签名校验 + 硬件合规自检（含 32KB 语音容量）+ 导出带瓦片数与碰撞框叠层的 PNG 给多模态 Vision Agent 自己“看图纠偏” |
| **纯内存校验与 Mod 发布** | `POST /api/v1/projects/{pid}/verify-mod`<br>`POST /api/v1/projects/{pid}/smoke-test`<br>`POST /api/v1/projects/{pid}/playtest`<br>`POST /api/v1/projects/{pid}/install-mod`<br>`GET /api/v1/projects/{pid}/export` | 校验内存差分补丁（硬盘 0 字节改版 ROM）→ 无头 BizHawk 纯内存热加载 68000+Z80 冒烟校验 → 启动练功房/高清端内存试玩 → 一键安装到主启动器 `char_mods/` 或导出 `.yyhchar` |

---

## 3. 零依赖 Python SDK 示例（`character_studio/studio_client.py`）

```python
from character_studio.studio_client import StudioClient

api = StudioClient("http://127.0.0.1:19940")

# 1. 克隆原创 Demo 创建新角色
api.create_project("flame_blade", name="炎刃 (Flame Blade)", kanji="炎刃", clone_from="azure_fang")

# 2. 批量导入本地 PNG / 绿幕图（或用 import_sprite_sheet 直接切精灵表）
# api.import_frame("flame_blade", "idle_1", "E:/art/idle_1.png", strip_greenscreen=True, bind_slots=[1])

# 3. 细粒度调整 5B 轻拳伤害与攻击框大小
hb44 = api.get_hitbox("flame_blade", 44)
hb44["attack_hdr"]["damage"] = 8
hb44["attack_boxes"][0]["hw"] = 18
api.update_hitbox("flame_blade", 44, **hb44)

# 4. 调整必杀技参数 & 导入 TTS 配音（8 轨 Z80 4-bit DPCM）
api.update_skills("flame_blade", {
    "rush_combo": {"dash_speed": 4.0, "wave_damage": 8},
    "sky_strike": {"warning_frames": 8, "pillar_damage": 22},
})
# api.import_voice("flame_blade", 2, "E:/tts/fire_wave.wav", pitch_semitones=-1.5, gain_db=2.0)
api.update_voice_params("flame_blade", 6, pitch_semitones=-2.0, gain_db=1.5)

# 5. 硬件自检 -> 渲染视觉验收图 -> 内存 Mod 校验（零 ROM 修改）-> 68000+Z80 内存冒烟 -> 安装至主启动器 & 导出 .yyhchar
assert api.rom_status()["ok"]
assert api.validate("flame_blade")["ok"]
api.render_anim_preview("flame_blade", 128, "flame_blade_5b_check.png")
report = api.verify_mod("flame_blade")
smoke = api.smoke_test("flame_blade")
api.install_mod_to_launcher("flame_blade", activate=True)
api.export_yyhchar("flame_blade", "flame_blade.yyhchar")
print(report["patch_bytes"], report["voice_bank_bytes"], smoke)
```
