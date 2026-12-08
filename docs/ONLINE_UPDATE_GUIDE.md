# YYH-AI 客户端在线更新架构与发版运维指南

本指南说明如何配置 **Cloudflare R2（主更新源）+ GitHub Releases（权威备用源）**，以及每次发布新版本时如何一键生成 **双层增量包 + Ed25519 离线签名清单**。

---

## 1. 核心架构概览

| 模块 | 文件 | 职责 |
|---|---|---|
| **零依赖 Ed25519 验签** | `scripts/updater_crypto.py` | 纯 Python 标准库实现 RFC 8032 Ed25519 签名与验签（单次验签 ~2.3 ms），杜绝镜像源或公共 CDN 被劫持投毒 |
| **增量更新引擎 + 双语弹窗** | `scripts/updater.py` | 多源自动容灾、HTTP Range 断点续传、SHA-256 校验、用户数据绝对保护、原子替换 + 失败自动回滚、无自定义 `.exe` 互斥锁安全重启 |
| **启动器 UI 集成** | `scripts/play_vs_ai.py` | 顶栏版本号旁轻量「🔄 检查更新 / ⬆ 新版本」按钮、启动后台静默检查（12h 冷却、离线零打扰）、设置持久化与 `--post-update-wait` 无冲突自重启 |
| **作者一键打包与签名工具** | `scripts/build_update_release.py` | 合规门禁扫描（零 ROM / 零存档 / 零版权美术 / 零 `.exe`）、核心补丁 ZIP 打包、大文件哈希复用、离线签名、生成 R2 与 GitHub 上传命令 |

### 双层增量更新机制（128 MB → 日常仅下 ~1 MB）

1. **核心热更包 `yyh-ai-vX.Y.Z-core.zip`（约 0.5–1.5 MB）**：包含 `scripts/`、`core/`、`lua/`、`character_studio/`（代码与原创示例，绝不含 `projects/`）、`hd_client/bin/yyh_hd.dll`、根目录 `.bat` 与文档。
2. **大体积按需文件表 `large_files`**：`models/*.onnx`（11–19 MB/个）、`hd_client/bin/genesis_plus_gx_hd.dll`（8.6 MB）、`hd_client/bin/SDL2.dll`（1.7 MB）。客户端对比本地文件 SHA-256，**完全一致则跳过下载**；若只新增或更新了 1 个模型，只拉取那 1 个文件并支持断点续传。
3. **绝对禁区（代码级硬拦截，永不触碰）**：`user_settings.json`、`roms/`、`replays/`、`captures/`、`hd_packs/`、`char_mods/`、`character_studio/projects/`、`runtime/`、`emulator/`。
4. **底层运行库兼容门控**：当某次重大版本升级了 `runtime/`（Python）或 `emulator/`（BizHawk）时，发版参数提升 `--min-base-version`（例如从 `2.0` 升到 `3.0`），旧客户端会自动拦截热覆盖并友好引导下载新完整包。

---

## 2. 一次性配置：私钥备份与 Cloudflare R2 自定义域名

### 2.1 妥善离线备份 Ed25519 签名私钥（极重要！）

当前工作区已自动生成正式密钥对并内嵌公钥到 `scripts/updater.py`：
- 私钥文件：`release_keys/ed25519_signing_key.json`（**已被 `.gitignore` 严格忽略，严禁提交到任何仓库！**）
- **务必将该文件复制到加密 U 盘或密码管理器备份**。若丢失私钥，已分发的老版本客户端将无法验证后续新公钥签发的更新清单。

如需主动轮换密钥（仅在首次正式对外发布前操作）：
```powershell
python scripts/build_update_release.py init-key --write-pubkey --force
```

### 2.2 配置 Cloudflare R2（永久免出口流量费 + 国内/全球直连）

1. 登录 [Cloudflare Dashboard](https://dash.cloudflare.com/) → 左侧进入 **R2 Object Storage** → 点击 **Create bucket**：
   - Bucket 名称建议：`yyh-ai-updates`
   - Location 选 **Automatic**（或 **Asia-Pacific (APAC)** 兼顾国内与东亚延迟）。
2. 进入该 Bucket → **Settings** → **Public access** → **Custom Domains** → 点击 **Connect Domain**：
   - 绑定你的子域名（需已托管在 Cloudflare DNS），例如：`updates.yourdomain.com`。
   - ⚠️ **不要使用 `*.r2.dev` 默认测试域名**（国内运营商普遍阻断且有官方限流，必须绑自定义域名）。
3. **配置两条 Cache Rule（Cloudflare 域名 → Caching → Cache Rules）**，确保客户端秒级感知新版本，同时大文件吃满边缘缓存：
   - 规则 1（清单不长缓存）：URI Path 等于 `/latest/update_manifest.json` → **Bypass cache**（或 Edge TTL = 60 秒）。
   - 规则 2（版本文件长缓存）：URI Path 前缀为 `/releases/` → **Eligible for cache**，Edge TTL = 30 天（所有版本文件按 tag 路径隔离且有 SHA-256 校验，永不冲突）。
4. 将你的 R2 域名一键写入客户端配置：
   ```powershell
   python scripts/build_update_release.py set-source --r2-url https://updates.yourdomain.com
   ```
   > **提示**：即便未来更换 R2 域名，老客户端只要连上 GitHub Releases 拿到一次带新 `mirrors` 列表的 **Ed25519 签名清单**，也会自动学习并保存新镜像地址！

5. 配置 `rclone`（推荐，支持目录同步与自定义 Header）或 `wrangler`：
   - 在 Cloudflare R2 → **Manage R2 API Tokens** 创建具备该 Bucket `Object Read & Write` 权限的 Token；
   - 运行 `rclone config` 新增名为 `r2` 的 S3 远程（Provider 选 `Cloudflare`，Endpoint 填 `https://<ACCOUNT_ID>.r2.cloudflarestorage.com`）。

---

## 3. 日常发版标准流程（每次更新 3 条命令）

假设你已完成新版本代码开发并打好了便携包目录 `release_build/dist/YYH-AI-v2.1.0-Windows-x64`（确认其中 `scripts/play_vs_ai.py` 的 `LAUNCHER_VERSION = "2.1.0"` 且包含最新的 `scripts/updater.py` 与 `scripts/updater_crypto.py`）：

### 第 1 步：一键构建双层增量包 + 合规扫描 + Ed25519 签名

```powershell
python scripts/build_update_release.py build `
  --dist-dir release_build/dist/YYH-AI-v2.1.0-Windows-x64 `
  --version 2.1.0 `
  --r2-url https://updates.yourdomain.com `
  --r2-bucket yyh-ai-updates `
  --prev-manifest release_build/update_out/v2.0.0/update_manifest.json `
  --notes-zh "新增 V2.7 抗远程四档 AI;优化 4P 手柄配对界面;修复部分角色回放显示" `
  --notes-en "Added V2.7 anti-zoner 4-tier AI;Improved 4P gamepad pairing;Fixed replay display edge cases"
```

> - 首次发版没有 `--prev-manifest` 时可省略该参数（并建议加 `--include-all-large` 一次性将全部模型传上 R2）。
> - 后续版本传入 `--prev-manifest` 后，未变动的 `models/*.onnx`、`genesis_plus_gx_hd.dll`、`SDL2.dll` 会自动复用旧版本 `tag`，**无需重复上传 50+ MB 模型文件**！

### 第 2 步：上传到 Cloudflare R2（主源）

先传版本资源，**最后**覆盖 `latest/update_manifest.json`（保证客户端拉到新清单时对应文件已就绪）：

```powershell
rclone copy release_build/update_out/v2.1.0/r2_site/releases r2:yyh-ai-updates/releases --progress
rclone copyto release_build/update_out/v2.1.0/r2_site/latest/update_manifest.json r2:yyh-ai-updates/latest/update_manifest.json --header-upload "Cache-Control: no-cache, max-age=60"
```

### 第 3 步：上传到 GitHub Releases（权威备用源）

在创建好 `v2.1.0` GitHub Release（附完整 `.zip` 与 GPGX 源码归档）后，将增量资产一并上传到同一 Release：

```powershell
gh release upload v2.1.0 release_build/update_out/v2.1.0/github_assets/* --repo hellojiaru/yyh-ai --clobber
```

### 第 4 步：离线/实机抽检

```powershell
python scripts/build_update_release.py verify --manifest release_build/update_out/v2.1.0/github_assets/update_manifest.json
```

打开一份旧版解压包点击顶栏「🔄 检查更新」，核对日志、增量体积与一键重启升级即完成发布。

---

## 4. 常见问题与排障

- **本地开发工作区点击更新被拦截？**  
  设计如此：检测到 `.git/` 或 `yyh/` + `release_build/` 时自动触发开发工作区防误覆盖保护，请复制一份到外部普通目录测试实机覆盖更新。
- **更新时提示 DLL 被占用？**  
  请先关闭正在运行的高清对战窗口或回放窗口（`yyh_hd.dll` 仅由对战子进程加载），再点「立即更新并重启」。
- **国内玩家无法连上 R2 域名时怎么办？**  
  客户端会自动无感回退至 GitHub Releases；也支持玩家在更新中心底部填入任意受信任的自定义镜像地址（因为有 **Ed25519 离线签名 + 全文件 SHA-256 校验**，即使走第三方镜像也绝对防篡改）。
