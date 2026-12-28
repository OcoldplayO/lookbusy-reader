# LookBusy Reader — 阶段二环境安装与交接指南（Windows / Tauri v2）

> 本文档面向负责**阶段二（Tauri v2 + Rust + Python Sidecar）**环境安装与后续客户端封装的 AI / 开发者。
> 所有路径、磁盘余量与接口契约均已在当前开发机上实测确认，请严格按本指南执行，避免污染 `C:` 系统盘或破坏阶段一成果。

---

## 1. 项目上下文与阶段一已完成状态

- **项目根目录**：`E:\workfeed`
- **应用定位**：本地优先（Local-First）跨平台精选信息流阅读器，采用原创办公风格伪装皮肤（纯中文版，后续按需接入 i18n）。
- **技术栈**：
  - 后端：Python `>= 3.12`（`uv` 管理）+ FastAPI + SQLite WAL（`backend/`）
  - 前端：React 18 + TypeScript + Vite 6（`frontend/`，构建产物 `frontend/dist/`，零外网 CDN）
- **阶段一已落地能力（直接复用，勿重复改造）**：
  1. **移除冗余依赖**：已从 `pyproject.toml` 与 `uv.lock` 移除未使用的 `playwright` 与 `greenlet`，为 PyInstaller 打包大幅瘦身。
  2. **皮肤去商标化与目录重命名**：
     - `frontend/src/skins/mail/`（ID: `mail`，名称：`经典蓝邮件`，简称：`邮件`，原 `outlook`）
     - `frontend/src/skins/docs/`（ID: `docs`，名称：`云端文档`，简称：`云文档`，原 `feishu`）
     - `frontend/src/skins/writer/`（ID: `writer`，名称：`文字工作台`，简称：`文档`，原 `wps`）
     - 前后端均内置旧 ID 兼容映射（`outlook → mail`、`feishu → docs`、`wps → writer`），旧数据库无需手动迁移。
  3. **原创多分辨率图标集**（位于 `E:\workfeed\assets\icons\`，由 `scripts/generate_icons.py` 离线生成，零商标）：
     - `app.ico` / `app.png`（默认中性文档标）
     - `skin_mail.ico` / `skin_mail.png`
     - `skin_docs.ico` / `skin_docs.png`
     - `skin_writer.ico` / `skin_writer.png`
     - 每个 `.ico` 均内含 `16 / 24 / 32 / 48 / 64 / 256 px` 多分辨率帧。
  4. **本地自定义伪装外观配置**：
     - 数据库 `settings.skin_overrides`（JSON，按皮肤 ID 存 `app_title` / `boss_title` / `icon_path`）与 `settings.sync_desktop_shortcut`（默认 `"true"`）。
     - 后端提供 `GET /api/appearance/icon/{skin_id}`（支持本地自定义 `.ico/.png/.svg` ≤ 2 MB，否则自动回退内置图标）。
     - 前端管理弹窗已新增 **「外观与伪装」** Tab，浏览器模式下可立即预览并生效。
  5. **后端桌面化前置改造**：
     - `backend/config.py` 已实现 `resolve_runtime_paths(...)`，自动区分 PyInstaller 冻结只读目录（`sys._MEIPASS`）与可写数据目录（`Path(sys.executable).parent`，支持 `LOOKBUSY_DATA_DIR` 环境变量覆盖）。
     - `backend/main.py` CORS 已改为 `allow_origin_regex`，放行本机任意端口及 `tauri://localhost` / `http://tauri.localhost`。
     - `backend/server_entry.py` 已提供 Sidecar 统一启动入口（动态端口 + 父进程退出自动回收 + 就绪握手协议）。
     - `frontend/src/api.ts` 已抽象 `getApiBase()` 与 `apiUrl()`，读取 `window.__LOOKBUSY_API_BASE__`。

---

## 2. 本机环境现状与磁盘规划

### 2.1 当前已探测环境
- **操作系统**：Windows（默认 Shell 为 **Windows PowerShell 5.1**，注意不支持 `&&` / `||`）
- **现有工具链**：
  - `node`: `D:\Install\nodejs\node.exe`
  - `npm`: `D:\Install\nodejs\npm.ps1`
  - `uv`: `D:\Python312\Scripts\uv.exe`
  - `rustc` / `cargo`: **未安装**
  - Visual Studio / C++ Build Tools (`cl.exe` / `vswhere.exe`): **未安装**
- **当前磁盘余量（阶段一执行时实测）**：
  - `C:` 约 **69.74 GB**（系统盘，尽量保护）
  - `D:` 约 **214.86 GB**（已有 `D:\Install\nodejs` 与 `D:\Python312`，**首选安装盘**）
  - `E:` 约 **177.30 GB**（项目目录 `E:\workfeed` 所在盘）
  - `F:` 约 **148.53 GB**

### 2.2 强制目录规划（全部落盘到 `D:\Install\`）
为保持与本机既有工具目录风格一致，避免占用 `C:` 系统盘，请严格使用以下路径：

| 组件 | 目标路径 / 环境变量 | 预估占用 |
| :--- | :--- | :--- |
| Rustup 工具链 | `RUSTUP_HOME = D:\Install\Rust\rustup` | ~1.0–1.5 GB |
| Cargo 缓存与二进制 | `CARGO_HOME = D:\Install\Rust\cargo` | ~0.5–1.0 GB |
| Rust 编译产物共享缓存（可选） | `CARGO_TARGET_DIR = D:\Install\Rust\target-cache` | ~1.5–3.0 GB |
| VS 2022 Build Tools 本体 | `D:\Install\VSBuildTools` | ~3.0–4.0 GB |
| VS 共享组件 / SDK | `D:\Install\VSBuildToolsShared` | ~0.8–1.2 GB |
| VS 安装下载缓存（装完可删） | `D:\Install\VSBuildToolsCache` | 临时 ~1.5 GB |

---

## 3. 分步安装流程（Windows PowerShell 5.1）

> ⚠️ **关键顺序**：必须先设置 `RUSTUP_HOME` 和 `CARGO_HOME` 用户环境变量，**再**运行 `rustup-init.exe`，否则 Rust 会默认装到 `C:\Users\cold\.rustup` 和 `.cargo`。

### 步骤 1：创建目录并设置持久化用户环境变量

```powershell
# 1. 创建目标目录
$dirs = @(
    "D:\Install\Rust\rustup",
    "D:\Install\Rust\cargo",
    "D:\Install\Rust\target-cache",
    "D:\Install\VSBuildTools",
    "D:\Install\VSBuildToolsShared",
    "D:\Install\VSBuildToolsCache"
)
foreach ($d in $dirs) { New-Item -ItemType Directory -Force -Path $d | Out-Null }

# 2. 写入用户级环境变量（持久化）
[Environment]::SetEnvironmentVariable("RUSTUP_HOME", "D:\Install\Rust\rustup", "User")
[Environment]::SetEnvironmentVariable("CARGO_HOME", "D:\Install\Rust\cargo", "User")
# 可选：集中放置 target 编译缓存，避免 E:\workfeed\src-tauri\target 膨胀
[Environment]::SetEnvironmentVariable("CARGO_TARGET_DIR", "D:\Install\Rust\target-cache", "User")

# 3. 将 D:\Install\Rust\cargo\bin 加入用户 Path（若尚未加入）
$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
$cargoBin = "D:\Install\Rust\cargo\bin"
if ($userPath -notlike "*$cargoBin*") {
    [Environment]::SetEnvironmentVariable("Path", "$userPath;$cargoBin", "User")
}

# 4. 在当前 PowerShell 会话立即生效
$env:RUSTUP_HOME = "D:\Install\Rust\rustup"
$env:CARGO_HOME = "D:\Install\Rust\cargo"
$env:CARGO_TARGET_DIR = "D:\Install\Rust\target-cache"
$env:Path = "$env:Path;$cargoBin"
```

### 步骤 2：安装 Visual Studio 2022 Build Tools（最小 C++ 桌面负载）

优先使用 `winget` 或官方 `vs_BuildTools.exe` 引导程序，仅安装 **MSVC v143 + Windows SDK**，不要装整个 Visual Studio IDE：

```powershell
# 下载官方引导程序（如网络受限，可由用户手动下载放到临时目录）
$vsExe = "$env:TEMP\vs_BuildTools.exe"
Invoke-WebRequest -Uri "https://aka.ms/vs/17/release/vs_BuildTools.exe" -OutFile $vsExe

# 交互或静默安装（注意需要管理员权限 UAC 确认）
Start-Process -FilePath $vsExe -Wait -ArgumentList @(
    "--installPath", "D:\Install\VSBuildTools",
    "--add", "Microsoft.VisualStudio.Workload.VCTools",
    "--includeRecommended",
    "--norestart",
    "--wait",
    "--passive",
    "--config"
)
```

> **提示**：命令行若不支持自定义共享组件/缓存路径，可在 GUI 向导「安装位置」页手动将三项分别设为：
> - 产品：`D:\Install\VSBuildTools`
> - 下载缓存：`D:\Install\VSBuildToolsCache`
> - 共享组件、工具和 SDK：`D:\Install\VSBuildToolsShared`
>
> 只勾选 **「使用 C++ 的桌面开发」**（保留默认勾选项：MSVC v143 + Windows 10/11 SDK）。安装完成后可安全删除 `D:\Install\VSBuildToolsCache` 释放空间。

### 步骤 3：安装 Rustup（`x86_64-pc-windows-msvc`）

如国内网络较慢，可先在当前会话设置官方镜像环境变量（可选）：

```powershell
# 可选：中国区镜像加速（如直连流畅可跳过）
$env:RUSTUP_DIST_SERVER = "https://rsproxy.cn"
$env:RUSTUP_UPDATE_ROOT = "https://rsproxy.cn/rustup"
```

下载并安装 Rust 稳定版（确保默认 host 为 `x86_64-pc-windows-msvc`）：

```powershell
$rustupExe = "$env:TEMP\rustup-init.exe"
Invoke-WebRequest -Uri "https://win.rustup.rs/x86_64" -OutFile $rustupExe
& $rustupExe -y --default-toolchain stable --default-host x86_64-pc-windows-msvc --no-modify-path
```

（可选）如需 Cargo crates.io 加速，在 `D:\Install\Rust\cargo\config.toml` 写入：

```toml
[source.crates-io]
replace-with = 'rsproxy-sparse'

[source.rsproxy-sparse]
registry = "sparse+https://rsproxy.cn/index/"
```

### 步骤 4：检查 Edge WebView2 Runtime

Windows 10/11 通常已内置，运行以下命令检查（任意一条有版本号即通过）：

```powershell
$wvKeys = @(
    "HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}",
    "HKCU:\Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
)
foreach ($k in $wvKeys) {
    if (Test-Path $k) {
        $p = Get-ItemProperty $k
        Write-Output "WebView2 found: $($p.pv) ($k)"
    }
}
```

若未检测到，从 Microsoft 官方下载 Evergreen Bootstrapper 安装（占用小、系统级共享）。

### 步骤 5：（进入阶段二编码时执行）安装打包工具依赖

仅在开始编写 `src-tauri/` 与打包脚本时执行：

- Python 侧（在 `E:\workfeed` 新增可选 extra `packaging` 或临时安装）：
  ```powershell
  uv add --optional packaging pyinstaller
  uv sync --extra dev --extra packaging
  ```
- 前端 / Tauri CLI 侧（在 `E:\workfeed\frontend`）：
  ```powershell
  cd E:\workfeed\frontend
  npm install -D "@tauri-apps/cli@^2"
  ```

---

## 4. 验收检查清单（客观 Pass/Fail）

新开一个 PowerShell 窗口（以验证持久化环境变量生效），执行以下检查：

```powershell
# 1. 环境变量与安装位置
Write-Output "RUSTUP_HOME=$env:RUSTUP_HOME"
Write-Output "CARGO_HOME=$env:CARGO_HOME"
Write-Output "CARGO_TARGET_DIR=$env:CARGO_TARGET_DIR"

# 2. Rust 工具链版本与 default host
rustc --version
cargo --version
rustup show

# 3. MSVC Build Tools 是否被识别
$vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
if (Test-Path $vswhere) { & $vswhere -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath } else { Write-Output "vswhere NOT FOUND" }

# 4. 磁盘余量复核（确认 C: 未被明显占用）
Get-PSDrive -PSProvider FileSystem | Select-Object Name, @{N='FreeGB';E={[math]::Round($_.Free/1GB,2)}}
```

**最小链接验证（证明 Rust + MSVC `link.exe` 完全打通）**：

```powershell
$probe = Join-Path $env:TEMP "rust_link_probe"
if (Test-Path $probe) { Remove-Item -Recurse -Force $probe }
cargo new $probe --bin
Push-Location $probe
try { cargo run } finally { Pop-Location; Remove-Item -Recurse -Force $probe }
```

通过标准：
- `RUSTUP_HOME`、`CARGO_HOME` 指向 `D:\Install\Rust\...`
- `rustup show` 显示默认工具链 `stable-x86_64-pc-windows-msvc`
- `vswhere` 返回 `D:\Install\VSBuildTools`
- `cargo run` 成功编译并输出 `Hello, world!`
- `C:` 剩余空间基本未下降（主力体积全部落在 `D:`）

---

## 5. 阶段二 Tauri v2 集成接口契约（开发备忘）

进入阶段二编码时，Rust 外壳无需重读整个后端代码，直接按以下契约对接即可：

### 5.1 Sidecar 启动与就绪握手
- **后端入口**：`backend/server_entry.py`（PyInstaller `--onedir --noconsole` 打包为 Sidecar `.exe`，或在开发期直接调用 `.venv\Scripts\python.exe -m backend.server_entry`）。
- **启动参数**：
  ```text
  --host 127.0.0.1 --port 0 --parent-pid <tauri_pid>
  ```
- **就绪握手**：子进程绑定端口并完成 FastAPI startup 后，会向 `stdout` 刷出一行：
  ```text
  LOOKBUSY_READY {"host":"127.0.0.1","port":51234,"url":"http://127.0.0.1:51234"}
  ```
- **进程回收**：
  - 后端内置守护线程每秒检测 `--parent-pid` 存活状态，父进程退出即自动 `should_exit = True`。
  - 建议 Rust 侧在 Windows 额外挂载 **Job Object（`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`）** 作为双保险，确保强杀无残留僵尸进程。

### 5.2 数据目录与前端地址注入
- **数据目录**：可通过环境变量 `LOOKBUSY_DATA_DIR` 指定可写数据目录（便携版建议留空，默认使用 `<exe_dir>\data\`）。
- **前端后端地址**：在 Tauri WebView 加载 `frontend/dist/index.html` 时（`initialization_script`），注入：
  ```js
  window.__LOOKBUSY_API_BASE__ = "http://127.0.0.1:<port>";
  ```
  `frontend/src/api.ts`、`ArticleBody.tsx`（按需图片代理）与 OPML 导出链接会自动指向该地址，零额外改动。

### 5.3 动态窗口 / 任务栏 / 托盘 / 桌面快捷方式图标联动
- **内置原创图标路径**：`E:\workfeed\assets\icons\`
  - `app.ico`、`skin_mail.ico`、`skin_docs.ico`、`skin_writer.ico`（对应 `.png` 同步存在）。
- **本地用户覆写读取**：读取 `GET /api/settings` 中的 `skin_overrides` JSON（按 `mail` / `docs` / `writer` 索引 `app_title` / `boss_title` / `icon_path`）与 `sync_desktop_shortcut`。
- **桌面 `.lnk` 同步策略**：
  - **严禁**修改 `.exe` 本体资源（会被 Windows 锁定并触发杀毒软件高危误报）。
  - 保持主程序本体不变，仅在用户开启 `sync_desktop_shortcut` 时更新桌面快捷方式 `.lnk` 的 `IconLocation`（及可选名称），并调用 `SHChangeNotify(SHCNE_ASSOCCHANGED, SHCNF_IDLIST, ...)` 刷新桌面图标缓存。
- **建议补充的原生桌面体验**：
  - 系统级全局老板键（Tauri `global-shortcut` 插件，一键隐藏/唤醒或触发老板键视图）。
  - 单实例锁（`single-instance` 插件，双击 `.lnk` 时唤醒置顶已有窗口）。
  - 窗口尺寸与位置记忆、外链交由系统默认浏览器打开。

---

## 6. 执行交接（2026-12-28 实测完成）

> 本节由执行方补写，用于对照 §2 规划、§3 步骤、§4 验收清单，说明**已做**与**未做**。
> 一句话结论：**编译链与打包工具链已全部可用并验证通过，C 盘净增约 170 MB。剩余全部是"必须进入编码阶段才能做"的事项。**

### 6.1 路径规划变更（与原 §2.2 的差异）

原计划全部落 `D:\Install\*`，实际按使用者要求收敛到**单一根目录 `D:\Toolchain\`**，其余层级与用途不变：

| 原规划路径 | 实际落地路径 | 用途 / 大小 |
| :--- | :--- | :--- |
| `D:\Install\Rust\rustup` | `D:\Toolchain\Rust\rustup` | `RUSTUP_HOME`，1354 MB |
| `D:\Install\Rust\cargo` | `D:\Toolchain\Rust\cargo` | `CARGO_HOME`，760 MB（含 registry 742 MB） |
| `D:\Install\Rust\target-cache` | `D:\Toolchain\Rust\target-cache` | `CARGO_TARGET_DIR`，当前仅探针产物 |
| `D:\Install\VSBuildTools` | `D:\Toolchain\VSBuildTools` | VS 本体（MSVC 14.44.35207 + Win SDK），3430.9 MB |
| `D:\Install\VSBuildToolsShared` | `D:\Toolchain\VSShared` | 共享组件，7 MB |
| `D:\Install\VSBuildToolsCache` | `D:\Toolchain\VSBuildToolsCache` | 引导器 `vs_BuildTools.exe`（17.14.38010.16），4.3 MB，可删 |
| —（原文档未覆盖） | `D:\Toolchain\WindowsKits` | Windows SDK 实体，1728 MB |
| —（原文档未覆盖） | `D:\Toolchain\VSProgramData` | VS 包缓存（原 `C:\ProgramData\Microsoft\VisualStudio`），1295.4 MB |
| —（原文档未覆盖） | `D:\Toolchain\PackageCache` | MSI/Burn 包缓存（原 `C:\ProgramData\Package Cache`），547.2 MB |
| —（原文档未覆盖） | `D:\Toolchain\VSBuildToolsInstaller` | VS 安装器引擎（原 `C:\Program Files (x86)\...\Installer`），174.4 MB |
| —（原文档未覆盖） | `D:\Toolchain\Cache\{uv,uv-python,npm}` | uv / npm 缓存，1784.6 MB |
| —（原文档未覆盖） | `D:\Toolchain\TauriCache` | Tauri 打包器（WiX/NSIS）缓存，当前 0（首次打包时填充） |

### 6.2 已完成事项（对照 §3 分步流程）

| §3 步骤 | 要求 | 实际结果 | 状态 |
| :--- | :--- | :--- | :--- |
| 步骤 1 | 建目录 + 持久化用户环境变量 + `Path` 追加 | 已写入 `HKCU\Environment`：`RUSTUP_HOME`、`CARGO_HOME`、`CARGO_TARGET_DIR`、`UV_CACHE_DIR`、`UV_PYTHON_INSTALL_DIR`；`D:\Toolchain\Rust\cargo\bin` 已在用户 `Path` | ✅ |
| 步骤 2 | VS 2022 Build Tools（仅 MSVC v143 + Win SDK） | `--passive` 静默安装，exit code 0；引擎 17.14.38010.16，MSVC `14.44.35207`，Windows SDK 26100 | ✅ |
| 步骤 3 | Rustup `stable-x86_64-pc-windows-msvc` | rustc / cargo **1.101.0**；默认工具链 `stable-x86_64-pc-windows-msvc`；`C:\Users\cold\.rustup`、`.cargo` **未生成** | ✅ |
| 步骤 3（可选） | rsproxy 镜像 | `D:\Toolchain\Rust\cargo\config.toml` 已写 sparse 源 + `git-fetch-with-cli`；crate 全部经 rsproxy 下载 | ✅ 已启用 |
| 步骤 4 | 检查 WebView2 | 已存在 `159.0.4402.78`，**无需安装** | ✅ 跳过 |
| 步骤 5 | PyInstaller | `pyproject.toml` 新增 `[project.optional-dependencies] packaging = ["pyinstaller>=6.11"]`；`uv sync --extra dev --extra packaging` 完成，**pyinstaller 6.22.3** | ✅ |
| 步骤 5 | Tauri CLI | `npm i -D @tauri-apps/cli@^2` → **tauri-cli 2.13.1**；额外加装 `@tauri-apps/api@^2` → **2.13.0** | ✅ |
| 附加 | Rust 依赖预热 | 临时 crate 执行 `cargo fetch`，预取 `tauri 2.13.1` / `tauri-build` / `global-shortcut` / `single-instance` / `opener` 全量依赖源码到 `cargo\registry`（742 MB），临时 crate 已删除 | ✅ |

### 6.3 验收结果（对照 §4 清单）

| §4 检查项 | 通过标准 | 实测 |
| :--- | :--- | :--- |
| `RUSTUP_HOME` / `CARGO_HOME` | 指向 D 盘 | `D:\Toolchain\Rust\rustup` / `D:\Toolchain\Rust\cargo` ✅ |
| `rustup show` 默认工具链 | `stable-x86_64-pc-windows-msvc` | ✅ active、default |
| `vswhere`（经 Junction 访问原路径） | 返回 `D:\Install\VSBuildTools`（实际为 `D:\Toolchain\VSBuildTools`） | ✅ |
| `cargo run` 链接探针 | 输出 `Hello, world!` | ✅ 两次通过（搬迁前 1m11s、搬迁后 0.87s 增量） |
| 实体 `link.exe` 位置 | 在 D 盘 | `D:\Toolchain\VSBuildTools\VC\Tools\MSVC\14.44.35207\bin\Hostx64\x64\link.exe` ✅ |
| `C:` 余量 | 未被明显占用 | 69.72 GB → **69.55 GB**，净增 170 MB（其中 17.2 MB 为有意保留的用户级 VS 状态，12.3 MB 为安装脚本/日志） ✅ |

### 6.4 C 盘占用与软链接（原文档未覆盖，本次新增实践）

VS Build Tools 有 5 处路径**不受 `--installPath` 控制**，已全部用**目录联接（Junction，非符号链接）**重定向到 D 盘：

| C 盘路径（安装器硬编码） | 指向 | 迁移体积 |
| :--- | :--- | :--- |
| `C:\Program Files (x86)\Windows Kits` | `D:\Toolchain\WindowsKits` | 1728 MB |
| `C:\Program Files (x86)\Microsoft Visual Studio\Installer` | `D:\Toolchain\VSBuildToolsInstaller` | 174.4 MB |
| `C:\Program Files (x86)\Microsoft Visual Studio\Shared` | `D:\Toolchain\VSShared` | 7 MB |
| `C:\ProgramData\Microsoft\VisualStudio` | `D:\Toolchain\VSProgramData` | 1295.4 MB |
| `C:\ProgramData\Package Cache` | `D:\Toolchain\PackageCache` | 547.2 MB |
| `C:\Users\cold\AppData\Local\tauri` | `D:\Toolchain\TauriCache` | 0（首次 `tauri build` 时下载 WiX+NSIS ≈ 90 MB） |

另外两处缓存改为**环境变量重定向 + 内容迁移 + 删除旧目录**（不加链接层）：

- uv：`C:\Users\cold\AppData\Local\uv`（296.3 MB）→ `D:\Toolchain\Cache\uv`
- npm：`D:\Cache\npm-cache`（1455.3 MB）→ `D:\Toolchain\Cache\npm`（`C:\Users\cold\.npmrc` 中 `cache=` 已改写）

C 盘唯一保留项：`C:\Users\cold\.npmrc`（几十字节配置）、`C:\Users\cold\AppData\Local\Microsoft\VisualStudio`（17.2 MB 用户级安装器状态）、`C:\Program Files\dotnet`（168.7 MB，**属既有 .NET 运行时，与本次安装无关，未动**）。

### 6.5 磁盘占用快照

- `D:\Toolchain` 合计 **10.83 GB**：`VSBuildTools` 3430.9 / `Rust` 2114.1 / `Cache` 1784.6 / `WindowsKits` 1728 / `VSProgramData` 1295.4 / `PackageCache` 547.2 / `VSBuildToolsInstaller` 174.4 / `VSShared` 7 / `VSBuildToolsCache` 4.3 / `TauriCache` 0（单位 MB）
- 余量：`C:` 69.55 GB、`D:` 204.98 GB、`E:` 177.37 GB

### 6.6 本次改动的项目文件（仅依赖声明，未改业务代码）

```
 M frontend/package.json        + @tauri-apps/cli (devDependencies) / @tauri-apps/api (dependencies)
 M frontend/package-lock.json
 M pyproject.toml               + [project.optional-dependencies] packaging = ["pyinstaller>=6.11"]
 M uv.lock
```

### 6.7 未完成事项（全部需进入编码阶段）

| 事项 | 依赖前提 | 说明 |
| :--- | :--- | :--- |
| `src-tauri/` 骨架、`Cargo.toml` 正式声明 `tauri` / `tauri-build` / 各 `tauri-plugin-*` | 目录尚未创建 | 依赖源码已预取，届时无需下载，仅编译 |
| `tauri.conf.json`、`capabilities/` 权限、`build.rs`、窗口/打包配置 | 同上 | 按 §5.1–5.3 契约编写 |
| Sidecar 打包脚本（PyInstaller `--onedir --noconsole` 打包 `backend/server_entry.py`） | 工具已就绪 | 只差 `.spec` / 构建脚本 |
| Rust 侧对接：`LOOKBUSY_READY` 握手解析、Job Object 兜底回收、`initialization_script` 注入 `__LOOKBUSY_API_BASE__` | 同上 | §5.1、§5.2 |
| 桌面能力：托盘、全局老板键（`global-shortcut`）、单实例锁（`single-instance`）、窗口尺寸记忆、外链走系统浏览器、`.lnk` 图标同步 + `SHChangeNotify` | 同上 | §5.3；注意**禁止改 `.exe` 资源** |
| 首次 `tauri build` 触发的 WiX / NSIS 下载 | 已有 `TauriCache` Junction | 约 90 MB，将直接落 D 盘 |
| i18n | — | 按 §1，纯中文版先行，后续按需接入 |

### 6.8 已知注意点（务必知晓）

1. **Trae 内置终端会误报工具缺失**：该进程环境是启动时快照，`RUSTUP_HOME` 是安装过程中才写入注册表的，因此在其内置终端跑 `rustc` 会报 `no default toolchain is configured`。**新开 PowerShell 窗口或重启 Trae 即正常**，非安装故障。
2. **VS 大版本自更新可能重建 `Installer` 目录**：首次安装时该 Junction 就曾被安装器替换成实体目录（原因是当时指向的是空目录）。现目录内已是真实引擎，通常为原地改写；若日后发现 C 盘又涨了 174 MB，重跑搬迁脚本即可：`C:\Users\cold\AppData\Local\Temp\toolchain_setup\relocate_c.ps1`（需提权，自带"已是 Junction 则跳过""复制不完整则回滚"保护）。
3. **`uv sync` 的 hardlink 警告可忽略**：缓存（D 盘）与 `.venv`（E 盘）不同卷，无法硬链接，自动退化为全量拷贝。想消掉警告可设 `UV_LINK_MODE=copy`。
4. **`CARGO_TARGET_DIR` 为全局用户变量**：所有 Rust 项目共用 `D:\Toolchain\Rust\target-cache`。若阶段二希望按项目隔离，可在 `E:\workfeed\src-tauri\.cargo\config.toml` 中覆盖 `build.target-dir`。
5. **打包前需先构建前端**：`tauri build` 之前必须先 `npm run build` 生成 `frontend/dist/`（当前已存在产物）。
