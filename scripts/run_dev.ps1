param(
    [switch]$Diagnostic
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$PythonExe = Join-Path $Root "engine\.venv\Scripts\python.exe"
$Token = [Guid]::NewGuid().ToString("N")

if (-not (Test-Path $PythonExe)) {
    Write-Error "Python virtual environment not found at $PythonExe. Run setup instructions in README.md."
}

Write-Host "Starting MemeCam Python Engine on 127.0.0.1:8765 (Preview: 8766)..." -ForegroundColor Cyan
$EngineArgs = @("-m", "engine.main", "--host", "127.0.0.1", "--ipc-port", "8765", "--preview-port", "8766", "--token", $Token)
if ($Diagnostic) {
    $EngineArgs += "--diagnostic"
}

$EngineProc = Start-Process -FilePath $PythonExe -ArgumentList $EngineArgs -WorkingDirectory $Root -PassThru

try {
    Start-Sleep -Seconds 2
    $Url = "http://127.0.0.1:1420/?ws=ws://127.0.0.1:8765&preview=http://127.0.0.1:8766&token=$Token"
    Write-Host "Opening MemeCam Studio UI at: $Url" -ForegroundColor Green
    Start-Process $Url
    Push-Location (Join-Path $Root "apps\desktop")
    npm run dev
}
finally {
    Pop-Location -ErrorAction SilentlyContinue
    if ($EngineProc -and -not $EngineProc.HasExited) {
        Write-Host "Stopping MemeCam Python Engine..." -ForegroundColor Yellow
        Stop-Process -Id $EngineProc.Id -Force -ErrorAction SilentlyContinue
    }
}
