param(
    [Parameter(Position = 0)]
    [string]$Mode = "",
    [int]$Port = 8765,
    [switch]$NoBrowser,
    [switch]$Rebuild,
    [switch]$SkipSidecar,
    [switch]$SkipTauri,
    [switch]$SkipZip,
    [switch]$SkipSmoke,
    [switch]$Help,
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$ExtraArgs
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path $Root ".venv\Scripts\python.exe"
$FrontendDir = Join-Path $Root "frontend"
$DistIndex = Join-Path $FrontendDir "dist\index.html"

function Show-Usage {
    Write-Host "LookBusy Reader — Windows 统一启动与打包入口" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "用法:"
    Write-Host "  .\start.ps1 [模式] [选项]"
    Write-Host ""
    Write-Host "模式:"
    Write-Host "  desktop   启动已打包便携版桌面端（默认，共享 <repo>\data；若未打包则回退 dev）"
    Write-Host "  dev       启动 Tauri v2 桌面端开发调试模式（可透传额外参数给 tauri CLI）"
    Write-Host "  web       启动本地 FastAPI Web 服务并自动打开浏览器"
    Write-Host "  build     执行完整 Windows 桌面端发布构建（scripts\build_desktop.ps1）"
    Write-Host "  help      显示本帮助信息"
    Write-Host ""
    Write-Host "常用示例:"
    Write-Host "  .\start.ps1                                            # 默认启动桌面端"
    Write-Host "  .\start.ps1 dev                                        # 启动 Tauri dev"
    Write-Host "  .\start.ps1 web -Port 8765 -NoBrowser -Rebuild         # 启动 Web 模式"
    Write-Host "  .\start.ps1 build                                      # 构建便携版 + ZIP + NSIS"
    Write-Host "  .\start.ps1 build -SkipSidecar -SkipSmoke              # 跳过指定构建阶段"
    Write-Host "  .\start.ps1 help                                       # 查看帮助"
    Write-Host ""
    Write-Host "说明:"
    Write-Host "  - 若仅传入 -Port / -NoBrowser / -Rebuild，将自动按 web 模式运行。"
    Write-Host "  - 若仅传入 -SkipSidecar / -SkipTauri / -SkipZip / -SkipSmoke，将自动按 build 模式运行。"
}

function Import-RustUserEnv {
    foreach ($varName in @("RUSTUP_HOME", "CARGO_HOME", "CARGO_TARGET_DIR")) {
        if (-not [Environment]::GetEnvironmentVariable($varName, "Process")) {
            $userVal = [Environment]::GetEnvironmentVariable($varName, "User")
            if ($userVal) {
                [Environment]::SetEnvironmentVariable($varName, $userVal, "Process")
            }
        }
    }

    $cargoHome = [Environment]::GetEnvironmentVariable("CARGO_HOME", "Process")
    if ($cargoHome) {
        $cargoBin = Join-Path $cargoHome "bin"
        if (($env:Path -split ';') -notcontains $cargoBin) {
            $env:Path = "$cargoBin;$env:Path"
        }
    }
}

$ModeLower = $Mode.Trim().ToLowerInvariant()

if ($Help -or $ModeLower -in @("help", "-h", "--help", "/?")) {
    Show-Usage
    exit 0
}

if ($ModeLower -eq "") {
    if ($PSBoundParameters.ContainsKey("Port") -or $NoBrowser -or $Rebuild) {
        $ModeLower = "web"
    } elseif ($SkipSidecar -or $SkipTauri -or $SkipZip -or $SkipSmoke) {
        $ModeLower = "build"
    } else {
        $ModeLower = "desktop"
    }
}

if ($ModeLower -eq "desktop") {
    $tauriConfPath = Join-Path $Root "src-tauri\tauri.conf.json"
    $PortableExe = $null
    if (Test-Path $tauriConfPath) {
        $tauriConf = Get-Content -Path $tauriConfPath -Raw -Encoding UTF8 | ConvertFrom-Json
        $Version = [string]$tauriConf.version
        if ($Version) {
            $PortableExe = Join-Path $Root "dist\LookBusyReader-v$Version-win64-portable\lookbusy-reader.exe"
        }
    }

    if ($PortableExe -and (Test-Path $PortableExe)) {
        $prevDataDir = [Environment]::GetEnvironmentVariable("LOOKBUSY_DATA_DIR", "Process")
        $targetDataDir = if ($prevDataDir) { $prevDataDir } else { Join-Path $Root "data" }
        if (-not (Test-Path $targetDataDir)) {
            New-Item -ItemType Directory -Path $targetDataDir -Force | Out-Null
        }

        try {
            [Environment]::SetEnvironmentVariable("LOOKBUSY_DATA_DIR", $targetDataDir, "Process")
            Start-Process -FilePath $PortableExe -WorkingDirectory (Split-Path -Parent $PortableExe) | Out-Null
        } finally {
            [Environment]::SetEnvironmentVariable("LOOKBUSY_DATA_DIR", $prevDataDir, "Process")
        }

        Write-Host "[LookBusyReader] 已启动桌面端: $PortableExe" -ForegroundColor Green
        Write-Host "[LookBusyReader] 数据目录: $targetDataDir" -ForegroundColor Cyan
        Write-Host "[LookBusyReader] 提示: 修改前后端代码后，请运行 .\start.ps1 build 更新桌面端产物。" -ForegroundColor DarkGray
        exit 0
    }

    Write-Host "[LookBusyReader] 未找到已打包桌面端产物，自动回退至 dev 模式..." -ForegroundColor Yellow
    $ModeLower = "dev"
}

if ($ModeLower -eq "dev") {
    Import-RustUserEnv
    Set-Location $Root
    if ($ExtraArgs -and $ExtraArgs.Count -gt 0) {
        & npm --prefix frontend run tauri -- @ExtraArgs
    } else {
        & npm --prefix frontend run tauri dev
    }
    exit $LASTEXITCODE
}

if ($ModeLower -eq "build") {
    $buildScript = Join-Path $Root "scripts\build_desktop.ps1"
    $buildParams = @{}
    if ($SkipSidecar) { $buildParams["SkipSidecar"] = $true }
    if ($SkipTauri) { $buildParams["SkipTauri"] = $true }
    if ($SkipZip) { $buildParams["SkipZip"] = $true }
    if ($SkipSmoke) { $buildParams["SkipSmoke"] = $true }
    & $buildScript @buildParams
    exit $LASTEXITCODE
}

if ($ModeLower -eq "web") {
    $BaseUrl = "http://127.0.0.1:$Port"

    if (-not (Test-Path $Python)) {
        Write-Host "[LookBusyReader] 未找到虚拟环境: $Python" -ForegroundColor Red
        Write-Host "请先在项目根目录运行: uv sync"
        exit 1
    }

    if ($Rebuild -or -not (Test-Path $DistIndex)) {
        Write-Host "[LookBusyReader] 正在构建本地前端资源 (frontend/dist)..." -ForegroundColor Cyan
        Push-Location $FrontendDir
        try {
            npm run build
            if ($LASTEXITCODE -ne 0) {
                throw "frontend build failed with exit code $LASTEXITCODE"
            }
        } finally {
            Pop-Location
        }
    }

    # Check if already running
    $alreadyUp = $false
    try {
        $resp = Invoke-WebRequest -Uri "$BaseUrl/api/health" -TimeoutSec 2 -UseBasicParsing
        if ($resp.StatusCode -eq 200) { $alreadyUp = $true }
    } catch {
        $alreadyUp = $false
    }

    if ($alreadyUp) {
        Write-Host "[LookBusyReader] 服务已在运行: $BaseUrl" -ForegroundColor Green
        if (-not $NoBrowser) {
            Start-Process $BaseUrl | Out-Null
        }
        exit 0
    }

    Write-Host "[LookBusyReader] 启动本地服务: $BaseUrl (按 Ctrl+C 停止)" -ForegroundColor Cyan

    if (-not $NoBrowser) {
        Start-Job -ScriptBlock {
            param($Url)
            for ($i = 0; $i -lt 30; $i++) {
                Start-Sleep -Milliseconds 300
                try {
                    $r = Invoke-WebRequest -Uri "$Url/api/health" -TimeoutSec 1 -UseBasicParsing
                    if ($r.StatusCode -eq 200) {
                        Start-Process $Url | Out-Null
                        break
                    }
                } catch {}
            }
        } -ArgumentList $BaseUrl | Out-Null
    }

    Set-Location $Root
    & $Python -m uvicorn backend.main:app --host 127.0.0.1 --port $Port
    exit $LASTEXITCODE
}

Write-Host "[LookBusyReader] 未知模式: $Mode" -ForegroundColor Red
Write-Host ""
Show-Usage
exit 1
