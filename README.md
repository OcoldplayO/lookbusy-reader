# LookBusy Reader

本地优先（Local-First）的跨平台精选信息流阅读器，采用**可插拔办公软件伪装皮肤**设计，零 Docker、零外网 CDN 依赖，适合个人长期订阅与低干扰阅读。

---

## 核心特性

- **多平台采集与单篇剪藏**
  - 独立博客 RSS/Atom（支持自动发现与 `trafilatura` 正文提取）
  - 微信公众号（微信读书 Web 直连按需手动拉取，支持应用内扫码登录）
  - X / Twitter（Guest 模式）、Threads、Reddit
  - **通用单篇链接剪藏**（`POST /api/clip`）：粘贴公开网页/论坛单帖/公众号链接自动提取结构化正文；遇到 Cloudflare 等防爬验证时优雅提示手动粘贴归档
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
├── backend/                  # FastAPI + SQLite WAL + 多平台抓取 + 安全图片代理
├── config/
│   ├── sources.example.json  # 公开示例订阅源（纳入 Git）
│   └── sources.local.json    # 个人本地订阅源（Git 忽略）
├── data/                     # 运行时 SQLite 数据库与本地登录凭证（Git 忽略）
├── frontend/                 # React 18 + TypeScript + Vite 6（含可插拔 skins/）
├── preview/                  # 本地原型与早期调研目录（Git 忽略）
├── tests/                    # 纯离线 pytest 测试套件
├── .github/workflows/ci.yml  # Ubuntu CI（后端测试 + 前端构建 + 脚本校验）
├── start.ps1                 # Windows 一键启动脚本
└── start.sh                  # macOS / Linux 一键启动脚本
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

- **Windows（PowerShell）**：

  ```powershell
  .\start.ps1
  # 可选参数：-Port 8765  -NoBrowser  -Rebuild
  ```

- **macOS / Linux**：

  ```bash
  ./start.sh
  # 可选参数：--port 8765  --no-browser  --rebuild
  ```

启动后访问 `http://127.0.0.1:8765`。脚本会自动检查是否需要构建 `frontend/dist`，并在服务就绪后打开浏览器。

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
