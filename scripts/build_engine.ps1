$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$PythonExe = Join-Path $Root "engine\.venv\Scripts\python.exe"
$SpecFile = Join-Path $Root "engine\memecam_engine.spec"
$BinDir = Join-Path $Root "apps\desktop\src-tauri\binaries"

New-Item -ItemType Directory -Force -Path $BinDir | Out-Null

Push-Location $Root
try {
    & $PythonExe -m PyInstaller --noconfirm --clean $SpecFile
    $BuiltExe = Join-Path $Root "dist\memecam-engine.exe"
    $TargetExe = Join-Path $BinDir "memecam-engine-x86_64-pc-windows-msvc.exe"
    Copy-Item -Force $BuiltExe $TargetExe
    Write-Host "Built Tauri sidecar executable: $TargetExe" -ForegroundColor Green
}
finally {
    Pop-Location
}
