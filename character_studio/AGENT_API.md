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
| **精灵导入与规范化** | `POST /api/v1/projects/{pid}/frames/import`<br>`POST /api/v1/projects/{pid}/frames/batch-import`<br>`POST /api/v1/projects/{pid}/frames/import-sheet`<br>`POST /api/v1/projects/{pid}/frames/{name}/transform`<br>`POST /api/v1/projects/{pid}/frames/normalize-batch`<br>`PUT /api/v1/projects/{pid}/slots` | 单帧 / 批量 / 网格精灵表自动切片；**v1.5 新增像素画无损缩放/平移/居中贴地 (`transform`) 与全帧身高比例+中轴线批量归一化 (`normalize-batch`)**，杜绝个别动作偏小或偏离 `X=56` 中轴 |
| **动作与智能判定框** | `GET /api/v1/projects/{pid}/animations`<br>`PUT /api/v1/projects/{pid}/animations/{aid}`<br>`GET /api/v1/projects/{pid}/hitboxes`<br>`POST /api/v1/projects/{pid}/hitboxes/auto-fit`<br>`POST /api/v1/projects/{pid}/hitboxes/{hb_id}/auto-fit`<br>`PUT /api/v1/projects/{pid}/hitboxes/{hb_id}` | 读取全部真机核验动作与 181 槽判定表；**v1.5 新增像素驱动全自动四层判定框贴合 (`auto-fit`)**——自动对齐推挤框、头/躯干/下肢三段受击框、攻击招式延长肢体攻击框与防御框（完整考虑动画 `dx/dy` 绘制偏移） |
| **技能与特效设计** | `PATCH /api/v1/projects/{pid}/skills`<br>`GET/PATCH /api/v1/projects/{pid}/fx`<br>`PUT/DELETE /api/v1/projects/{pid}/fx/{fx_key}`<br>`POST /api/v1/projects/{pid}/fx/{fx_key}/import` | **9 大模块化技能原型自由切换**（突进连斩 / 1~3 发直线或散射气功波 / 空中弹雨 / 定点落柱 / 瞬身绕背分身 / 聚气再生 / **周身范围爆破 AoE** / **升龙对空斩 DP** / 浮空超杀齐射）；自由设定 **24 种搓招与按键**、SP 灵力消耗、伤害、受击效果（轻/重/倒地/挑空/破防）、判定尺寸、绑定角色动作与绑定特效；并支持 **8 槽独立 FX 特效工坊**（6 大主题风格 + PNG/绿幕上传 + 像素直写） |
| **声音与配音** | `GET /api/v1/projects/{pid}/voices`<br>`POST /api/v1/projects/{pid}/voices/{slot}`<br>`POST /api/v1/projects/{pid}/voices/batch-import`<br>`PATCH /api/v1/projects/{pid}/voices/{slot}`<br>`POST /api/v1/projects/{pid}/voices/synth-defaults`<br>`GET /api/v1/projects/{pid}/voices/{slot}/audio.wav?mode=dpcm` | 8 轨真实 MD Z80 4-bit DPCM 语音银行（`0x002E0000`, 32KB, 8kHz）：导入任意 TTS/录音 WAV（支持本地 `file_path` 或 `wav_b64`）、自动去静音/变调/增益/裁切、试听 MD 实机音质或一键合成原创配音 |
| **质检门禁与视觉反馈** | `GET /api/v1/rom-status`<br>`GET /api/v1/projects/{pid}/quality-audit`<br>`GET /api/v1/projects/{pid}/validate`<br>`GET /api/v1/projects/{pid}/render-sheet`<br>`GET /api/v1/projects/{pid}/animations/{aid}/preview.png` | **v1.5 强制交付质检门禁**：五维 0–100 量化体检（VDP 瓦片预算 / 居中与脚底对齐 / 帧间体型一致性 / 判定框像素贴合度 / 必杀技与语音完整性），严重偏移或受击框脱靶将直接阻断 `/validate` |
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

# 2b. [v1.5 强制交付步骤] 批量比例/居中归一化 + 全 181 槽像素驱动判定框自动贴合
api.normalize_frames("flame_blade")
api.autofit_hitboxes("flame_blade")

# 3. 细粒度调整 5B 轻拳伤害与攻击框大小
hb44 = api.get_hitbox("flame_blade", 44)
hb44["attack_hdr"]["damage"] = 8
hb44["attack_boxes"][0]["hw"] = 18
api.update_hitbox("flame_blade", 44, **hb44)

# 4. 设计 7 槽模块化必杀技（自由切换 9 大原型、搓招、伤害、受击、绑定动作与特效）+ 8 槽 FX 特效工坊
api.update_fx_style("flame_blade", global_style="flame")
# api.import_fx_png("flame_blade", "proj_orb", "E:/art/fireball_32x32.png", strip_greenscreen=True)
api.update_skills("flame_blade", {
    "rush_combo": {"name": "炎龙升空斩", "behavior": "rising_upper", "cmd_motion": "626", "cmd_button": "B", "sp_cost": 16, "damage": 16, "hit_effect": "launch", "box_scale": "large", "anim_id": 131, "fx_sprite": "slash_wave", "rise_vy": 5.0, "forward_vx": 2.5},
    "ground_projectile": {"name": "三连烈焰弹", "behavior": "projectile_beam", "cmd_motion": "236", "cmd_button": "B", "sp_cost": 10, "damage": 14, "hit_effect": "knockdown", "fx_sprite": "proj_orb", "shot_count": 3, "proj_speed": 6.5, "spread_vy": 1.5},
    "sky_strike": {"name": "烈焰爆裂环", "behavior": "nova_burst", "cmd_motion": "ab", "sp_cost": 26, "damage": 20, "hit_effect": "knockdown", "box_scale": "huge", "fx_sprite": "heal_pillar", "burst_radius": 36},
    "air_barrage": {"cmd_motion": "214", "cmd_button": "B", "damage": 12},
})
# api.import_voice("flame_blade", 2, "E:/tts/fire_wave.wav", pitch_semitones=-1.5, gain_db=2.0)
api.update_voice_params("flame_blade", 6, pitch_semitones=-2.0, gain_db=1.5)

# 5. [v1.5 量化体检门禁 >=85/100] -> 硬件自检 -> 视觉验收图 -> 内存 Mod 校验 -> 68000+Z80 内存冒烟 -> 安装 & 导出
assert api.rom_status()["ok"]
audit = api.quality_audit("flame_blade")
assert audit["ok"] and audit["score"] >= 85, f"Quality gate failed: {audit['score']} ({audit['hard_errors']})"
assert api.validate("flame_blade")["ok"]
api.render_anim_preview("flame_blade", 19, "flame_blade_charge_check.png")
api.render_anim_preview("flame_blade", 128, "flame_blade_5b_check.png")
report = api.verify_mod("flame_blade")
smoke = api.smoke_test("flame_blade")
api.install_mod_to_launcher("flame_blade", activate=True)
api.export_yyhchar("flame_blade", "flame_blade.yyhchar")
print(audit["score"], audit["grade"], report["patch_bytes"], report["voice_bank_bytes"], smoke)
```

---

## 4. AI Agent 交付红线（v1.5 Quality Gate）

任何 AI Agent 在交付 `.yyhchar` Mod 给人类玩家之前，**必须**走完以下 5 步自动校准与体检，把人工返工压缩到“仅需微调个别手感细节”：

1. **全帧比例与中轴线归一化**：调用 `POST /frames/normalize-batch`（或在抽取阶段锁定统一缩放系数与 `X=56` 躯干中轴、`Y=78` 脚底基线），杜绝像举手/起跳帧突然缩水、或人物整体偏移中轴线的问题；
2. **181 槽像素驱动判定框贴合**：调用 `POST /hitboxes/auto-fit`，让推挤框、三段受击框、延伸肢体攻击框与防御框全部自动紧贴真实前景像素（并同步动画关键帧 `dx/dy` 绘制偏移）；
3. **量化体检 ≥ 85 分（A / S 级）**：调用 `GET /quality-audit`，确保 `ok=True`、`hard_errors=[]`、`avg_hurtbox_coverage >= 0.75`、`avg_pushbox_dx <= 6.0`、无严重体型异常帧；
4. **多模态视觉复检**：导出 `/render-sheet` 以及关键动作的 `/animations/{aid}/preview.png`（至少抽查 `#0 待机`、`#6 前跳`、`#19 蓄气`、`#128 5B`、`#130 5A` 和主力必杀技），肉眼确认人物比例统一、无脱靶框；
5. **实机纯内存冒烟**：调用 `/validate`（0 errors）、`/verify-mod`（磁盘 0 份改版 ROM）、`/smoke-test`（`crashed=False`、`z80_voice_frames>0`）后再导出 `.yyhchar`。
