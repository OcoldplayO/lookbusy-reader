# LookBusy Reader — Desktop client launcher (Tauri v2 dev / CLI wrapper)
# Automatically loads persisted Rust user env vars for stale terminal sessions.

$ErrorActionPreference = "Stop"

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

Set-Location $PSScriptRoot

if ($args.Count -gt 0) {
    & npm --prefix frontend run tauri -- @args
} else {
    & npm --prefix frontend run tauri dev
}
exit $LASTEXITCODE
