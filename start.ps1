param(
    [int]$Port = 8765,
    [switch]$NoBrowser,
    [switch]$Rebuild
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path $Root ".venv\Scripts\python.exe"
$FrontendDir = Join-Path $Root "frontend"
$DistIndex = Join-Path $FrontendDir "dist\index.html"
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
