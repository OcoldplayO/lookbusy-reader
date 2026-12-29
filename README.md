# LookBusy Reader

本地优先（Local-First）的跨平台精选信息流阅读器，采用**可插拔办公软件伪装皮肤**设计，零 Docker、零外网 CDN 依赖，适合个人长期订阅与低干扰阅读。

---

## 核心特性

- **多平台采集与单篇剪藏**
  - 独立博客 RSS/Atom（支持自动发现与 `trafilatura` 正文提取）
  - 微信公众号（微信读书 Web 直连按需手动拉取，支持应用内扫码登录）
  - X / Twitter（Guest 模式）、Threads、Reddit
  - **通用单篇链接剪藏**（`POST /api/clip`）：粘贴公开网页/论坛单帖/公众号链接自动提取结构化正文；遇到 Cloudflare 等防爬验证时优雅提示手动粘贴归档
  - **高效订阅源管理**：支持单条粘贴自动识别平台、多行批量粘贴（1/2/3 列，含去重、可达性校验与逐条回执）、OPML / JSON 导入导出与删除二次确认
- **纯文优先 + 零落盘按需图片代理**
  - 默认纯文阅读，点击后经本地 `/api/proxy/image` 内存透传显示配图（不落盘缓存）
  - 严格域名白名单 + SSRF 非公网 IP 拦截（兼容 Clash / Windows TUN Fake-IP 映射）
- **目录即插件的皮肤系统**
  - 内置 3 套原创办公风格伪装皮肤（均不含第三方商标与原版 Logo，支持在「源管理 → 外观与伪装」中按本地配置自定义标题与图标）：
    - `mail`：经典蓝邮件（老板键：空收件箱待办）
    - `docs`：云端文档（老板键：可编辑周会纪要）
    - `writer`：文字工作台（老板键：可编辑 A4 复盘文档）
  - 统一规范与模板详见 [`frontend/src/skins/SKIN_SPEC.md`](frontend/src/skins/SKIN_SPEC.md)
- **低调交互与快捷键**
  - `j` / `k` 切换文章，`s` 收藏，`m` 切换已读，`/` 搜索，`Esc` 瞬切老板键
  - 支持「办公别名」模式，隐藏真实订阅源名称
  - 全屏 / 半屏（`<=1059px`）/ 窄屏（`<=739px`）三档响应式布局

---

## 目录结构

```text
lookbusy-reader/
├── assets/icons/             # 原创多尺寸几何图标（mail / docs / writer / app）
├── backend/                  # FastAPI + SQLite WAL + 多平台抓取 + 安全图片代理
├── config/
│   ├── sources.example.json  # 公开示例订阅源（纳入 Git）
│   └── sources.local.json    # 个人本地订阅源（Git 忽略）
├── data/                     # 运行时 SQLite 数据库与本地登录凭证（Git 忽略）
├── dist/                     # 桌面版打包产物（便携版目录/ZIP、NSIS 安装程序，Git 忽略）
├── frontend/                 # React 18 + TypeScript + Vite 6（含可插拔 skins/）
├── preview/                  # 本地原型与早期调研目录（Git 忽略）
├── scripts/                  # Sidecar 打包与桌面端一键构建脚本
├── src-tauri/                # Tauri v2 + Rust 桌面客户端壳子与 Win32 托盘/快捷方式模块
├── tests/                    # 纯离线 pytest 测试套件
├── .github/workflows/ci.yml  # Ubuntu CI（后端测试 + 前端构建 + 脚本校验）
├── AGENTS.md                 # 面向 AI / 开发者的项目工程规范与构建红线
├── start.ps1                 # Windows 统一启动与打包入口（桌面端 / 开发 / Web / 构建）
└── start.sh                  # macOS / Linux 一键启动脚本（Web 模式）
```

---

## 快速启动

### 环境依赖

- Python `>= 3.12` 与 [`uv`](https://docs.astral.sh/uv/)
- Node.js `>= 20`（用于构建前端静态资源 `frontend/dist`）

### 安装依赖

```bash
uv sync
cd frontend && npm ci && cd ..
```

### 启动服务

- **Windows（PowerShell，统一入口 `.\start.ps1`）**：

  ```powershell
  .\start.ps1               # 默认启动已打包桌面端（共享 data/；未构建时自动回退 dev）
  .\start.ps1 web           # 启动本地 Web 服务（可选：-Port 8765  -NoBrowser  -Rebuild）
  .\start.ps1 dev           # 启动 Tauri v2 桌面端开发调试模式
  .\start.ps1 build         # 构建便携版目录/ZIP + NSIS 安装程序（输出至 dist/）
  .\start.ps1 help          # 查看完整参数说明
  ```

- **macOS / Linux**：

  ```bash
  ./start.sh
  # 可选参数：--port 8765  --no-browser  --rebuild
  ```

Web 模式启动后访问 `http://127.0.0.1:8765`。脚本会自动检查是否需要构建 `frontend/dist`，并在服务就绪后打开浏览器。

---

## 桌面客户端（Windows）

项目同时支持基于 **Tauri v2 + Rust + PyInstaller `--onedir` Sidecar** 的原生 Windows 桌面客户端（无需安装 Docker，打包产物亦无需预装 Python / Node.js）：

- **前置环境（仅开发调试 / 自行打包需要）**：
  - Rust `stable-x86_64-pc-windows-msvc`
  - Visual Studio 2022 Build Tools（勾选「使用 C++ 的桌面开发」工作负载）
  - Microsoft Edge WebView2 Runtime（Windows 10/11 通常已内置）
  - Python 打包依赖：`uv sync --extra dev --extra packaging`

- **常用命令**（统一经由 `.\start.ps1` 调用）：

  ```powershell
  .\start.ps1               # 启动已打包便携版桌面端（注入 LOOKBUSY_DATA_DIR=<repo>\data）
  .\start.ps1 dev           # 开发调试（Tauri dev，自动加载用户级 Rust 环境变量）
  .\start.ps1 build         # 发布打包（生成便携版目录/ZIP 与简体中文 NSIS 安装程序至 dist/）
  ```

  > 修改前后端代码后，需重新运行 `.\start.ps1 build` 才会更新 `dist/` 下的桌面端发布产物。

- **数据目录规则**（优先级从高到低）：
  1. 环境变量 `LOOKBUSY_DATA_DIR`（显式指定目录）
  2. 便携模式：检测到 `lookbusy-reader.exe` 同级存在 `portable.flag` 时，使用 `<exe_dir>/data`
  3. 安装模式（NSIS）：使用 `%LOCALAPPDATA%\LookBusyReader\data`（卸载/升级不丢失阅读数据）

- **桌面端特性**：`Alt+Q` 全局快速显示/隐藏、`Esc` 窗口内老板键、系统托盘（皮肤快切 / 显示隐藏 / 彻底退出）、关闭按钮（`×`）确认弹窗（可记住选择）、动态窗口/任务栏/托盘图标与桌面快捷方式同步（不修改 `.exe` 资源）。

---

## 个人订阅配置（与代码解耦）

仓库仅包含通用示例源 [`config/sources.example.json`](config/sources.example.json)。建议将个人订阅维护在被 Git 忽略的 `config/sources.local.json` 中：

```bash
# 首次克隆：复制模板后按需编辑
cp config/sources.example.json config/sources.local.json
```

数据库初始化时的加载优先级：

1. 环境变量 `LOOKBUSY_SOURCES_FILE`（兼容 `WORKFEED_SOURCES_FILE`，指定自定义路径）
2. `config/sources.local.json`（个人本地订阅，Git 忽略）
3. `config/sources.example.json`（仓库自带示例源）
4. 内置空白「单篇精选剪藏」兜底源

在网页端增删订阅后，可随时将当前数据库中的订阅清单回写备份到本地配置文件：

```bash
uv run python -m backend.db export-local
```

> 换机迁移只需拷贝 `config/sources.local.json`（或整个 `data/` 目录）即可恢复。

---

## 拓展新皮肤

1. 阅读规范文档：[`frontend/src/skins/SKIN_SPEC.md`](frontend/src/skins/SKIN_SPEC.md)
2. 复制模板目录 [`frontend/src/skins/_template/`](frontend/src/skins/_template/index.tsx) 为 `frontend/src/skins/<your-skin>/`
3. 实现皮肤组件、样式与老板键组件，前端构建时自动发现并挂载，无需修改核心代码。

---

## 测试与构建

```bash
# 安装测试依赖并运行纯离线后端测试（不访问外网、不碰真实数据库）
uv sync --extra dev
uv run pytest -v

# 前端类型检查与生产构建
cd frontend && npm run build
```

---

## 免责声明

- 本项目仅供个人本地学习、资料整理与低频阅读使用，不含任何商业用途。
- 微信公众号等第三方平台采用低频、按需的手动同步策略，不提供高频批量抓取能力，也不包含任何绕过验证码或反爬验证机制。
- 请遵守各目标平台的服务条款与版权规范，勿将个人登录凭证或缓存数据提交至公开仓库。
