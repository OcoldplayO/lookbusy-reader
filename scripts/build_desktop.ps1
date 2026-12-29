# LookBusy Reader — Unified Windows desktop release builder (Phase 2B)
# Produces BOTH:
#   1. Portable self-contained directory + ZIP under dist\
#   2. NSIS installer (.exe) under dist\

param(
    [switch]$SkipSidecar,
    [switch]$SkipTauri,
    [switch]$SkipZip,
    [switch]$SkipSmoke
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $RepoRoot

# Load persisted Rust user env vars for stale terminal sessions.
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

$tauriConfPath = Join-Path $RepoRoot "src-tauri\tauri.conf.json"
$tauriConf = Get-Content -Path $tauriConfPath -Raw -Encoding UTF8 | ConvertFrom-Json
$Version = [string]$tauriConf.version
if (-not $Version) {
    throw "Could not read version from $tauriConfPath"
}

$TargetDir = if ($env:CARGO_TARGET_DIR) {
    $env:CARGO_TARGET_DIR
} else {
    Join-Path $RepoRoot "src-tauri\target"
}

$SidecarStageDir = Join-Path $RepoRoot "src-tauri\binaries\sidecar"
$DistRoot = Join-Path $RepoRoot "dist"
$PortableName = "LookBusyReader-v$Version-win64-portable"
$PortableDir = Join-Path $DistRoot $PortableName
$PortableZip = Join-Path $DistRoot "$PortableName.zip"
$SetupOut = Join-Path $DistRoot "LookBusyReader-v$Version-win64-setup.exe"

Write-Host "=== [1/6] Build frontend dist ===" -ForegroundColor Cyan
& npm --prefix frontend run build
if ($LASTEXITCODE -ne 0) { throw "Frontend build failed (exit $LASTEXITCODE)" }
if (-not (Test-Path (Join-Path $RepoRoot "frontend\dist\index.html"))) {
    throw "frontend/dist/index.html missing after build"
}

if (-not $SkipSidecar) {
    Write-Host "=== [2/6] Build PyInstaller --onedir Sidecar ===" -ForegroundColor Cyan
    $sidecarArgs = @("run", "python", "scripts/build_sidecar.py")
    if ($SkipSmoke) {
        $sidecarArgs += "--skip-smoke"
    }
    & uv @sidecarArgs
    if ($LASTEXITCODE -ne 0) { throw "Sidecar build failed (exit $LASTEXITCODE)" }
} else {
    Write-Host "=== [2/6] Skip Sidecar build ===" -ForegroundColor Yellow
}

if (-not (Test-Path (Join-Path $SidecarStageDir "lookbusy-server.exe"))) {
    throw "Sidecar executable missing: $SidecarStageDir\lookbusy-server.exe"
}

if (-not $SkipTauri) {
    Write-Host "=== [3/6] Build Tauri v2 release + NSIS installer ===" -ForegroundColor Cyan
    & node frontend/scripts/tauri-cli.mjs build --config src-tauri/tauri.release.conf.json
    if ($LASTEXITCODE -ne 0) { throw "Tauri release build failed (exit $LASTEXITCODE)" }
} else {
    Write-Host "=== [3/6] Skip Tauri build ===" -ForegroundColor Yellow
}

Write-Host "=== [4/6] Locate release binaries ===" -ForegroundColor Cyan
$ReleaseExe = Join-Path $TargetDir "release\lookbusy-reader.exe"
if (-not (Test-Path $ReleaseExe)) {
    throw "Release executable not found: $ReleaseExe"
}
$NsisDir = Join-Path $TargetDir "release\bundle\nsis"
$NsisCandidates = @(Get-ChildItem -Path $NsisDir -Filter "*-setup.exe" -File -ErrorAction SilentlyContinue)
if ($NsisCandidates.Count -eq 0) {
    throw "NSIS installer (*-setup.exe) not found under: $NsisDir"
}
$NsisInstaller = ($NsisCandidates | Sort-Object LastWriteTime -Descending | Select-Object -First 1).FullName

Write-Host "=== [5/6] Assemble Portable directory, ZIP, and NSIS artifact ===" -ForegroundColor Cyan
New-Item -ItemType Directory -Path $DistRoot -Force | Out-Null

$PortableDirPrefix = $PortableDir.ToLowerInvariant()
$runningReaders = @(Get-CimInstance Win32_Process -Filter "Name='lookbusy-reader.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.ExecutablePath -and $_.ExecutablePath.ToLowerInvariant().StartsWith($PortableDirPrefix) })
$runningSidecars = @(Get-CimInstance Win32_Process -Filter "Name='lookbusy-server.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.ExecutablePath -and $_.ExecutablePath.ToLowerInvariant().StartsWith($PortableDirPrefix) })
if ($runningReaders.Count -gt 0 -or $runningSidecars.Count -gt 0) {
    throw "检测到便携版桌面端进程正在运行（reader=$($runningReaders.Count), sidecar=$($runningSidecars.Count)），请先退出应用后再重新构建。"
}

$PortableDataDir = Join-Path $PortableDir "data"
$PreservedDataDir = Join-Path $DistRoot (".preserve-data-" + $PID)
$DataPreserved = $false
if (Test-Path $PortableDataDir) {
    if (Test-Path $PreservedDataDir) {
        Remove-Item -Path $PreservedDataDir -Recurse -Force
    }
    Move-Item -Path $PortableDataDir -Destination $PreservedDataDir -Force
    $DataPreserved = $true
    Write-Host "[preserve] 已暂存既有便携目录 data/ 至同盘临时位置（不会打入 ZIP）" -ForegroundColor Yellow
}

try {
    if (Test-Path $PortableDir) {
        Remove-Item -Path $PortableDir -Recurse -Force
    }
    New-Item -ItemType Directory -Path $PortableDir -Force | Out-Null

    Copy-Item -Path $ReleaseExe -Destination (Join-Path $PortableDir "lookbusy-reader.exe") -Force
    Copy-Item -Path $SidecarStageDir -Destination (Join-Path $PortableDir "sidecar") -Recurse -Force
    Copy-Item -Path (Join-Path $RepoRoot "assets\icons") -Destination (Join-Path $PortableDir "assets\icons") -Recurse -Force

    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    $portableFlagText = "此文件存在时，客户端以绿色便携模式运行，所有数据保存在本目录下的 ./data 文件夹中。`r`n"
    [System.IO.File]::WriteAllText((Join-Path $PortableDir "portable.flag"), $portableFlagText, $utf8NoBom)

    $guideLines = @(
        "LookBusy Reader v$Version（Windows 绿色便携版）"
        "================================================"
        ""
        "1. 启动方式"
        "   双击 lookbusy-reader.exe 即可启动，无需安装 Python 或 Node.js。"
        ""
        "2. 常用快捷键"
        "   - Alt + Q：全局快速显示 / 隐藏主窗口"
        "   - Esc：窗口内切换老板键伪装视图"
        "   - j / k：切换文章；s：收藏；m：切换已读；/：搜索"
        ""
        "3. 数据目录说明"
        "   - 当前目录包含 portable.flag，默认为便携模式：数据库、配置与自定义图标"
        "     均保存在本目录下的 ./data 文件夹中，可整个文件夹直接拷贝迁移。"
        "   - 如需切换为系统用户目录（%LOCALAPPDATA%\LookBusyReader\data），"
        "     删除本目录下的 portable.flag 文件即可。"
        "   - 也可通过环境变量 LOOKBUSY_DATA_DIR 显式指定数据目录。"
        ""
        "4. 关闭与托盘"
        "   - 点击右上角 × 可选择隐藏到系统托盘或直接退出，并支持记住选择。"
        "   - 右键系统托盘图标可快速切换皮肤、老板键或彻底退出程序。"
        ""
    )
    [System.IO.File]::WriteAllText((Join-Path $PortableDir "使用说明.txt"), ($guideLines -join "`r`n"), $utf8NoBom)

    Copy-Item -Path $NsisInstaller -Destination $SetupOut -Force

    if (-not $SkipZip) {
        if (Test-Path $PortableZip) {
            Remove-Item -Path $PortableZip -Force
        }
        $zipScript = @'
import sys, zipfile
from pathlib import Path
portable_dir = Path(sys.argv[1]).resolve()
zip_path = Path(sys.argv[2]).resolve()
base = portable_dir.parent
with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
    for item in sorted(portable_dir.rglob("*")):
        if item.is_file():
            zf.write(item, item.relative_to(base).as_posix())
print(f"[zip] Created {zip_path} ({zip_path.stat().st_size / (1024 * 1024):.1f} MB)")
'@
        $zipScriptPath = Join-Path ([System.IO.Path]::GetTempPath()) ("lookbusy-zip-" + $PID + ".py")
        try {
            [System.IO.File]::WriteAllText($zipScriptPath, $zipScript, $utf8NoBom)
            & uv run python $zipScriptPath $PortableDir $PortableZip
            if ($LASTEXITCODE -ne 0) { throw "Portable ZIP creation failed (exit $LASTEXITCODE)" }
        } finally {
            if (Test-Path $zipScriptPath) {
                Remove-Item -Path $zipScriptPath -Force -ErrorAction SilentlyContinue
            }
        }
    }

    if (-not $SkipSmoke) {
        Write-Host "=== [6/6] Isolated Portable cold-start smoke test ===" -ForegroundColor Cyan
        $smokeDir = Join-Path $env:TEMP ("lookbusy-portable-smoke-" + $PID)
        if (Test-Path $smokeDir) {
            Remove-Item -Path $smokeDir -Recurse -Force
        }
        Copy-Item -Path $PortableDir -Destination $smokeDir -Recurse -Force

        $prevDataDir = [Environment]::GetEnvironmentVariable("LOOKBUSY_DATA_DIR", "Process")
        [Environment]::SetEnvironmentVariable("LOOKBUSY_DATA_DIR", $null, "Process")

        $smokeExe = Join-Path $smokeDir "lookbusy-reader.exe"
        $smokeSidecarPrefix = (Join-Path $smokeDir "sidecar").ToLowerInvariant()
        $smokeExeLower = $smokeExe.ToLowerInvariant()
        $proc = $null
        try {
            $proc = Start-Process -FilePath $smokeExe -WorkingDirectory $smokeDir -PassThru
            $deadline = (Get-Date).AddSeconds(25)
            $apiBase = $null
            $sidecarPid = $null

            while ((Get-Date) -lt $deadline) {
                if ($proc.HasExited) {
                    throw "lookbusy-reader.exe exited prematurely with code $($proc.ExitCode)"
                }
                $sidecarProcs = @(Get-CimInstance Win32_Process -Filter "Name='lookbusy-server.exe'" -ErrorAction SilentlyContinue |
                    Where-Object { $_.ExecutablePath -and $_.ExecutablePath.ToLowerInvariant().StartsWith($smokeSidecarPrefix) })
                if ($sidecarProcs.Count -gt 0) {
                    $sidecarPid = [int]$sidecarProcs[0].ProcessId
                    $conn = Get-NetTCPConnection -OwningProcess $sidecarPid -State Listen -ErrorAction SilentlyContinue |
                        Select-Object -First 1
                    if ($conn) {
                        $apiBase = "http://127.0.0.1:$($conn.LocalPort)"
                        break
                    }
                }
                Start-Sleep -Milliseconds 300
            }

            if (-not $apiBase) {
                throw "Timed out waiting for packaged lookbusy-server.exe to listen on loopback TCP"
            }

            $dbPath = Join-Path $smokeDir "data\workfeed.db"
            $dbDeadline = (Get-Date).AddSeconds(5)
            while (-not (Test-Path $dbPath) -and (Get-Date) -lt $dbDeadline) {
                Start-Sleep -Milliseconds 200
            }
            if (-not (Test-Path $dbPath)) {
                throw "Expected portable SQLite DB not created: $dbPath"
            }

            $healthResp = Invoke-WebRequest -Uri "$apiBase/api/health" -UseBasicParsing -TimeoutSec 10
            $healthJson = $healthResp.Content | ConvertFrom-Json
            if ($healthResp.StatusCode -ne 200 -or -not $healthJson.ok) {
                throw "Portable /api/health failed: HTTP $($healthResp.StatusCode)"
            }

            $bootResp = Invoke-WebRequest -Uri "$apiBase/api/bootstrap" -UseBasicParsing -TimeoutSec 10
            $bootJson = $bootResp.Content | ConvertFrom-Json
            if ($bootResp.StatusCode -ne 200 -or -not $bootJson.sources -or -not $bootJson.settings) {
                throw "Portable /api/bootstrap failed: HTTP $($bootResp.StatusCode)"
            }

            $iconResp = Invoke-WebRequest -Uri "$apiBase/api/appearance/icon/mail" -UseBasicParsing -TimeoutSec 10
            if ($iconResp.StatusCode -ne 200 -or $iconResp.RawContentLength -le 0) {
                throw "Portable /api/appearance/icon/mail failed: HTTP $($iconResp.StatusCode)"
            }

            Write-Host "[smoke] PASS: $apiBase | sidecarPid=$sidecarPid | sources=$($bootJson.sources.Count) | db=data\workfeed.db" -ForegroundColor Green
        } finally {
            [Environment]::SetEnvironmentVariable("LOOKBUSY_DATA_DIR", $prevDataDir, "Process")
            if ($proc -and -not $proc.HasExited) {
                Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
            }
            Start-Sleep -Seconds 3

            $leftReaders = @(Get-CimInstance Win32_Process -Filter "Name='lookbusy-reader.exe'" -ErrorAction SilentlyContinue |
                Where-Object { $_.ExecutablePath -and $_.ExecutablePath.ToLowerInvariant() -eq $smokeExeLower })
            $leftSidecars = @(Get-CimInstance Win32_Process -Filter "Name='lookbusy-server.exe'" -ErrorAction SilentlyContinue |
                Where-Object { $_.ExecutablePath -and $_.ExecutablePath.ToLowerInvariant().StartsWith($smokeSidecarPrefix) })

            if ($leftReaders.Count -gt 0 -or $leftSidecars.Count -gt 0) {
                foreach ($p in ($leftReaders + $leftSidecars)) {
                    Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
                }
                if (Test-Path $smokeDir) { Remove-Item -Path $smokeDir -Recurse -Force -ErrorAction SilentlyContinue }
                throw "Orphan process(es) detected after terminating lookbusy-reader.exe: readers=$($leftReaders.Count), sidecars=$($leftSidecars.Count)"
            }

            if (Test-Path $smokeDir) {
                Remove-Item -Path $smokeDir -Recurse -Force -ErrorAction SilentlyContinue
            }
        }
    } else {
        Write-Host "=== [6/6] Skip isolated Portable smoke test ===" -ForegroundColor Yellow
    }
} finally {
    if ($DataPreserved -and (Test-Path $PreservedDataDir)) {
        if ((Test-Path $PortableDir) -and (-not (Test-Path $PortableDataDir))) {
            Move-Item -Path $PreservedDataDir -Destination $PortableDataDir -Force
            Write-Host "[preserve] 已恢复既有便携目录 data/（未打入 ZIP）: $PortableDataDir" -ForegroundColor Yellow
        } else {
            Write-Host "[preserve] 警告: 未能自动恢复暂存的便携目录 data/，请手动检查: $PreservedDataDir" -ForegroundColor Red
        }
    }
}

Write-Host ""
Write-Host "=== Build Artifacts Summary ===" -ForegroundColor Green
$portableFiles = @(Get-ChildItem -Path $PortableDir -Recurse -File)
$portableBytes = ($portableFiles | Measure-Object -Property Length -Sum).Sum
$setupBytes = (Get-Item -Path $SetupOut).Length
Write-Host ("  Portable Dir : {0} ({1} files, {2:N1} MB)" -f $PortableDir, $portableFiles.Count, ($portableBytes / 1MB))
if (-not $SkipZip -and (Test-Path $PortableZip)) {
    $zipBytes = (Get-Item -Path $PortableZip).Length
    Write-Host ("  Portable ZIP : {0} ({1:N1} MB)" -f $PortableZip, ($zipBytes / 1MB))
}
Write-Host ("  NSIS Setup   : {0} ({1:N1} MB)" -f $SetupOut, ($setupBytes / 1MB))
