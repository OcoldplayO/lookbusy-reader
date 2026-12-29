# AGENTS.md — LookBusy Reader 工程约束

本文件面向参与本仓库开发与维护的 AI Agent 与开发者，约束目录职责、构建边界、隐私红线与桌面端契约。

---

## 1. 项目定位与目录地图

本地优先（Local-First）跨平台信息流阅读器：FastAPI + SQLite WAL 后端、React 18 + TypeScript + Vite 6 前端、Tauri v2 + Rust + PyInstaller `--onedir` Sidecar 桌面客户端。零 Docker、零外网 CDN 依赖。

```text
assets/icons/   # 原创多分辨率几何图标（app / skin_mail / skin_docs / skin_writer）
backend/        # FastAPI 服务、SQLite 存储、抓取器、源导入器、图片代理、Sidecar 入口
config/         # sources.example.json（入库）；sources.local.json（Git 忽略）
data/           # 运行时 SQLite 数据库与本地登录凭证（Git 忽略）
dist/           # Windows 桌面打包产物：便携版目录/ZIP 与 NSIS 安装包（Git 忽略）
frontend/       # Vite + React 前端与可插拔 skins/（含 SKIN_SPEC.md）
preview/        # 本地原型、调研与本机环境备忘（Git 忽略）
scripts/        # Sidecar 与桌面端构建脚本
src-tauri/      # Tauri v2 + Rust 桌面壳子、托盘与快捷方式模块
tests/          # 纯离线 pytest 测试套件
```

---

## 2. 构建与产物边界（核心红线）

- `npm --prefix frontend run build` **仅**更新 `frontend/dist/`（供 Web 模式与 Tauri 开发模式使用）。
- `dist/` 下的 Windows 桌面发布产物（`LookBusyReader-v*-win64-portable/`、`.zip`、`-setup.exe`）**不会**随前端构建或后端修改自动更新。
- 只要改动了 `backend/` 或 `frontend/` 且用户需要更新桌面端交付物，必须提示或执行 `.\start.ps1 build`（内部调用 `scripts/build_desktop.ps1`，依次完成：前端构建 → PyInstaller `--onedir` Sidecar → Tauri v2 release + NSIS → 干净便携目录与 ZIP 组装 → 隔离冷启动冒烟测试）。

---

## 3. 统一启动入口

- **Windows**：统一使用根目录 `.\start.ps1`，禁止在根目录继续新增分散的 `.ps1` 启动脚本。
  - `.\start.ps1` / `.\start.ps1 desktop`：启动已打包桌面端（注入 `LOOKBUSY_DATA_DIR=<repo>\data` 共享数据；产物缺失时自动回退到 `dev`）
  - `.\start.ps1 dev [tauri args...]`：Tauri 开发调试模式（自动加载用户级 Rust 环境变量）
  - `.\start.ps1 web [-Port 8765] [-NoBrowser] [-Rebuild]`：本地 Web 服务模式
  - `.\start.ps1 build [-SkipSidecar] [-SkipTauri] [-SkipZip] [-SkipSmoke]`：构建桌面端全部发布产物
  - `.\start.ps1 help`：查看命令速查
- **macOS / Linux & CI**：使用 `start.sh`（必须保留 `#!/usr/bin/env bash\n` 与 **LF** 换行符，由 `tests/test_repo_hygiene.py` 与 CI 强制校验）。

---

## 4. 隐私与仓库卫生红线

- **严禁提交个人数据**：`config/sources.local.json`、`data/`、`preview/`、`dist/`、`build/`、`frontend/dist/`、`src-tauri/target/`、`src-tauri/binaries/` 均为 Git 忽略项。不得在任何受追踪代码、文档、测试或发布包中写入个人订阅源 handle/URL、Cookie/Token 或本机用户路径（如 `C:\Users\...`）。
- **便携 ZIP 必须纯净**：`dist/LookBusyReader-v*-win64-portable.zip` 严禁包含 `data/` 目录；构建脚本在重建前应保护既有便携目录 `data/` 并在 ZIP 与冒烟测试完成后恢复。
- **零外网 CDN 与去商标化**：`frontend/dist/` 产物中严禁出现外网 CDN 地址（`cdn.jsdelivr.net`、`unpkg.com`、`cdnjs.cloudflare.com`、`fonts.googleapis.com`、`fonts.gstatic.com`），UI 文案、图标与打包资源中严禁使用第三方办公软件商标（仅允许后端/前端保留旧皮肤 ID 的纯内部兼容映射，禁止暴露到界面或资源文件名）。

---

## 5. 核心架构与桌面端契约

- **Sidecar 启动与回收**：统一入口 `backend/server_entry.py`，启动参数 `--host 127.0.0.1 --port 0 --parent-pid <pid>`；完成 startup 后向 `stdout` 输出单行 `LOOKBUSY_READY {"host":...,"port":...,"url":...}`。后端守护线程轮询父进程存活，Windows Rust 侧额外挂载 Job Object（`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`）兜底回收。
- **数据目录优先级**（高 → 低）：`LOOKBUSY_DATA_DIR` 环境变量 > `portable.flag` 同级 `<exe_dir>/data` > `%LOCALAPPDATA%\LookBusyReader\data`（Web 与开发模式默认 `<repo>/data`）。
- **PyInstaller `--onedir` 路径分离**：通过 `backend/config.py:resolve_runtime_paths(...)` 严格区分只读资源目录（`sys._MEIPASS`）与可写数据目录（`Path(sys.executable).parent`）。
- **前端后端地址注入**：Tauri `initialization_script` 注入 `window.__LOOKBUSY_API_BASE__`；所有 API 请求、图片代理与导出链接必须经由 `frontend/src/api.ts` 中的 `apiUrl()` 拼接。
- **动态伪装与图标联动**：仅在启用同步时更新桌面快捷方式 `.lnk` 的 `IconLocation`（及名称）并调用 `SHChangeNotify`；**严禁**修改 `.exe` 本体 PE 资源。
- **安全图片代理**：`/api/proxy/image` 保持纯内存透传（零落盘缓存），并保留域名白名单与 SSRF 非公网 IP 拦截。

---

## 6. 编码与验证约定

- **Windows Shell 与脚本编码**：默认 Shell 为 **Windows PowerShell 5.1**，不支持 `&&` / `||`（改用 `;` 并检查 `$LASTEXITCODE`）。含中文的 `.ps1` 文件必须使用 **UTF-8 with BOM**（`\xef\xbb\xbf`）保存，避免 CP936 乱码或解析失败。
- **纯离线测试**：`pytest` 禁止访问外网或读写 `data/workfeed.db`；保持 `backend.main.discover_rss_url` 可被 monkeypatch。
- **SQLite 线程安全**：启用 WAL，每次操作使用短生命周期连接（`with get_conn() as conn:`），严禁跨线程共享连接。
- **交付前验证**：
  - 后端测试：`.\.venv\Scripts\pytest.exe -q`
  - 前端构建：`npm --prefix frontend run build`
  - 涉及桌面端交付时：`.\start.ps1 build`（含隔离冷启动冒烟测试 `[smoke] PASS`）
