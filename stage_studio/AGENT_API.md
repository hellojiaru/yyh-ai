# YYH Stage Studio — Agent API 使用指南 (`/api/v1`)

地图工坊提供**零鉴权、支持 CORS、自带 OpenAPI 3.1 规范的本地 REST API**（默认端口 **`19970`**，避开角色工坊 `19940` 与高清工坊 `19960`），严格遵循 **「100% 零版权 ROM 资产 · 原创双层 2048×1024 高清画布 + GPU 天气着色器 + 实时 68000 WRAM 地形机关与物理规则 + 可选循环 WAV BGM」** 合规架构。

---

## 1. 服务发现入口

启动 `启动_地图工坊.bat` 或在主启动器「Mods 扩展中心 → 🏯 地图 Mod」点击「🏯 地图工坊」后：

- **可视化工作台**：`http://127.0.0.1:19970/`
- **Agent 指南 (JSON)**：`GET http://127.0.0.1:19970/api/v1/agent-guide`
- **OpenAPI 3.1 Schema**：`GET http://127.0.0.1:19970/api/v1/openapi.json`
- **全量目录（ROM 状态 / 8 原版模板 / 6 主题预设 / 9 天气着色器 / 8 地形机关 / 已安装 `.yyhstage`）**：`GET http://127.0.0.1:19970/api/v1/catalog`
- **2048×1024 构图安全区与双线脚线标尺图**：`GET http://127.0.0.1:19970/api/v1/blueprint.png`

---

## 2. Python SDK 快速端到端工作流 (`stage_studio/studio_client.py`)

```python
from stage_studio.studio_client import StageStudioClient

api = StageStudioClient("http://127.0.0.1:19970")

# 1. 创建新地图工程（可一键生成 2048x1024 无缝双层底图 + 配套光影与机关）
api.create_project(
    "volcanic_caldera",
    name_zh="焦热魔界 · 熔岩火山口",
    name_en="Volcanic Caldera",
    author="Community",
    theme_id="volcanic_caldera",
    overwrite=True,
)

# 2. 可选：上传自定义手绘 / AI 绘图的 2048x1024 远景(Plane B)与前景(Plane A)，并自动无缝化与抠天
# api.upload_layer("volcanic_caldera", "plane_b", "E:/art/sky.png", make_seamless=True)
# api.upload_layer("volcanic_caldera", "plane_a", "E:/art/floor.png", strip_sky="auto", make_seamless=True)

# 3. 自定义天气着色器、物理规则与最多 8 个交互式地形机关
api.update_config("volcanic_caldera", {
    "visual": {"weather_type": "embers", "weather_intensity": 0.9},
    "rules": {"gravity_scale": 0.92, "start_sp_pct": 40, "spirit_regen": 5.0},
})

# 4. 5 维质量体检 (>= 85 分)
audit = api.audit("volcanic_caldera")
assert audit["ok"] and audit["score"] >= 85

# 5. 真实 OpenGL 3.3 无头实机验收（验证双层纹理、天气着色器与真实 WRAM 机关触发次数！）
res = api.playtest("volcanic_caldera", p1_slug="yusuke", p2_slug="toguro", headless=True, headless_frames=365)
assert res["ok"] and res["verify"]["custom_stage"]["tex_b"] is True
assert res["verify"]["custom_stage"]["triggers"] > 0

# 6. 一键安装到启动器 stage_mods/（立即出现在「Mods 扩展中心 → 地图 Mod」与主界面「对战场地」下拉框！）
api.install_to_launcher("volcanic_caldera", enable=True, select_in_launcher=True)
```

---

## 3. 游戏中实时热重载与探针快捷键 (`yyh_hd.dll`)
- **`Ctrl + F7`**：游戏中免重启**热重载自定义地图的纹理、着色器、天气、BGM 与地形机关**
- **`Ctrl + F8`**：开启/关闭探针 HUD，实时显示 `STAGE=CUSTOM:<id> (BASE=XX GIM=N TRIG=CNT W=T)`
- **`F12`**：保存 1280×768 无损实机截图
