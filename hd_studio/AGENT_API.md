# YYH HD Pack Studio — Agent API 使用指南 (`/api/v1`)

高清工坊内置了一套**零鉴权、支持 CORS、自带 OpenAPI 3.1 规范的本地 REST API**，严格遵循 **「零版权底图 · 本地 ROM 实时参考 · 支持原版 11 角色与自定义 `.yyhchar` 角色独立高清化 · 支持导入已有高清包二次精修与轻量增量补丁」** 合规架构。

---

## 1. 服务发现入口（直接发给你的 AI Agent）

启动 `启动_高清工坊.bat`（默认监听 `http://127.0.0.1:19960`，端口占用时自动顺延）后：

- **Agent 指南 (JSON)**：`GET http://127.0.0.1:19960/api/v1/agent-guide`
- **完整 OpenAPI 3.1 Schema**：`GET http://127.0.0.1:19960/api/v1/openapi.json`
- **全量目录（ROM 状态 / 11 原版角色 / 8 舞台 / 自定义 `.yyhchar` 角色 / 已安装高清包）**：`GET http://127.0.0.1:19960/api/v1/catalog`

---

## 2. 角色键名规范（`fighter_key`）

| 目标类型 | `fighter_key` 格式 | 打包后路径 |
| :--- | :--- | :--- |
| **原版 11 角色 (1P)** | `yusuke`、`hiei`、`kurama`、`kuwabara`、`genkai`、`sensui`、`jin`、`itsuki`、`elder_toguro`、`chu`、`toguro` | `fighters/<slug>_l4_{atlas.png,meta.bin}` + `portraits/portrait_XX.png` |
| **原版 2P/3P/4P 皮肤** | `yusuke_p2`、`hiei_p3`、`toguro_p4` | `fighters/<slug>_p2_l4_{atlas.png,meta.bin}` |
| **自定义 `.yyhchar` 角色 (1P)** | `custom:<mod_id>`（如 `custom:azure_fang`、`custom:kof_terry`） | `custom_fighters/<mod_id>/l4_{atlas.png,meta.bin}` + `portrait.png` |
| **自定义角色 2P/3P/4P 皮肤** | `custom:<mod_id>:p2` | `custom_fighters/<mod_id>/p2_l4_{atlas.png,meta.bin}` |

> 自定义 `.yyhchar` 角色的高清包与 ROM 借用槽位**完全解耦**——无论对局时系统将该角色动态挂载到哪个槽位，`yyh_hd.dll` 都会通过 `mod_id` 自动动态绑定对应的高清 L4 图集与高清头像，**绝不干扰其他原版角色！**

---

## 3. 两大典型 Agent 工作流示例（Python SDK `hd_studio/studio_client.py`）

### 场景 A：导入现有高清包进行二次精修 → 导出超轻量“增量补丁包”
```python
from hd_studio.studio_client import HDStudioClient

api = HDStudioClient("http://127.0.0.1:19960")

# 1. 一键解包已安装的完整高清包到可编辑工程
api.import_pack(source_pack_id="yyh_hd_complete_v2", new_project_id="yusuke_polish_patch", overwrite=True)

# 2. 替换浦饭的第 1 帧并自动去白边 + 1:1 稳脚校准（或微调 off_x/off_y）
api.import_pose_hd("yusuke_polish_patch", "yusuke", "pose_001", "E:/art/yusuke_idle_v2.png", strip_bg="auto", defringe=True)
api.update_pose("yusuke_polish_patch", "yusuke", "pose_001", off_y=0.0)

# 3. 检查增量差异 & 5 维质检 (>= 85 分) & 视觉总览图
print(api.diff("yusuke_polish_patch"))
audit = api.audit("yusuke_polish_patch")
assert audit["ok"] and audit["score"] >= 85
api.render_contact_sheet("yusuke_polish_patch", "yusuke", "yusuke_mod_sheet.png", only_modified=True)

# 4. 真机 OpenGL 3.3 无头截图验收（验证 L4 命中 + 补丁包叠加在原包之上！）
res = api.playtest("yusuke_polish_patch", fighter_key="yusuke", stage_id=0, mode="patch",
                   headless_frames=80, headless_shot_out="verify_yusuke_patch.png")
assert res["ok"] and res["verify"]["l4_hits"][0] is True

# 5. 导出仅包含修改帧的轻量补丁包 (.yyhpack) 或直接安装到启动器顶部优先级
api.export_yyhpack("yusuke_polish_patch", "yusuke_polish.yyhpack", mode="patch")
api.install_to_launcher("yusuke_polish_patch", mode="patch", enable=True)
```

### 场景 B：为自定义 `.yyhchar` 新角色制作独立高清包（4×4 网格一站式流水线 + 2P 异色皮肤 + 实机必杀技验收）
```python
from hd_studio.studio_client import HDStudioClient

api = HDStudioClient("http://127.0.0.1:19960")

# 1. 创建工程并自动解析 kof_terry 全部唯一动作帧与精确 VDP FNV-1a 哈希
api.create_project("kof_terry_hd", name_zh="特瑞 · L4 赛璐璐高清包", init_custom_fighters=["kof_terry"], overwrite=True)

# 2. 一键导出带编号的 4×4 参考网格图 + portrait_ref_256.png + grids_manifest.json
grids = api.export_ref_grids("kof_terry_hd", "custom:kof_terry", "E:/work/terry_grids", cols=4, rows=4)

# 3. 将画师 / AI 生成的 4×4 重绘大图按页直接导入（自动切分 + 6px 去网格线 + 护白衣参考引导抠图 + 去白边 + 1:1 稳脚校准！）
for i in range(grids["sheet_count"]):
    rep = api.import_sprite_sheet(
        "kof_terry_hd", "custom:kof_terry", f"E:/work/terry_hd_sheet_{i+1:02d}.png",
        sheet_index=i, cols=4, rows=4, edge_inset=6, strip_bg="auto", use_ref_key=True,
    )
    print(f"Sheet {i+1}: imported={rep['imported_count']}, avg_fringe={rep['avg_white_fringe_pct']}%")
api.import_portrait("kof_terry_hd", "custom:kof_terry", "E:/work/terry_portrait.png")

# 4. 可选：全局微调整体身高比例 / 一键派生 2P 苍蓝异色皮肤（自动保护黑墨线、白衣与肤色！）
api.batch_transform("kof_terry_hd", "custom:kof_terry", scale_mul=0.98, dy=0.0)
api.generate_alt_skin("kof_terry_hd", "custom:kof_terry", target_color_slot=1, preset="kof_blue")

# 5. 真机 OpenGL 3.3 实机必杀技抓拍验收（自动叠层已启用高清底包 + 自动跳过开场「始め」硬直！）
res = api.playtest(
    "kof_terry_hd", fighter_key="custom:kof_terry", opponent_slug="hiei", stage_id=14,
    action_preset="special_dd_b", headless_shot_out="verify_terry_geyser.png",
)
assert res["ok"] and res["verify"]["l4_hits"][0] is True

# 6. 导出独立 .yyhpack 并安装到主启动器
api.export_yyhpack("kof_terry_hd", "kof_terry_hd.yyhpack", mode="full")
api.install_to_launcher("kof_terry_hd", mode="full", enable=True)
```

---

## 4. 引擎实时创作者快捷键（`yyh_hd.dll`）
- **`F7`**：实时开关 L4 高清角色（与内置赛璐璐着色器瞬间对比）
- **`Ctrl + F7`**：**热重载所有高清扩展包**（在高清工坊点击安装后无需重启游戏直接刷新画面！）
- **`Ctrl + F8`**：**开启/关闭 HD 帧探针 HUD**（实时显示当前舞台 ID、P1/P2 `mod_id`、当前帧 `POSE=XXX` 与 `L4:HIT/MISS`）
- **`F12`**：保存 1280×768 无损实机截图
