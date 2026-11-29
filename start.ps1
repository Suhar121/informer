# Starts Agent Call on http://localhost:8000 (one process serves API + app).
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$venv = if ($env:AGENTCALL_VENV) { $env:AGENTCALL_VENV } else { Join-Path $root "backend\.venv" }
$py = Join-Path $venv "Scripts\python.exe"

if (-not (Test-Path $py)) {
    Write-Host "Creating Python environment..."
    python -m venv $venv
    & $py -m pip install --quiet --upgrade pip
    & $py -m pip install --quiet -r (Join-Path $root "backend\requirements.txt")
}

$index = Join-Path $root "frontend\dist\index.html"
$needBuild = -not (Test-Path $index)
if (-not $needBuild) {
    $newest = Get-ChildItem (Join-Path $root "frontend\src"), (Join-Path $root "frontend\public") -Recurse -File |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
    $needBuild = $newest.LastWriteTime -gt (Get-Item $index).LastWriteTime
}
if ($needBuild) {
    Write-Host "Building the web app..."
    Push-Location (Join-Path $root "frontend")
    try {
        if (-not (Test-Path "node_modules")) { npm ci --no-audit --no-fund }
        npm run build
    } finally { Pop-Location }
}

$lan = (Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
    Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" } | Select-Object -First 1).IPAddress
Write-Host "Agent Call is running (Ctrl+C to stop)"
Write-Host "  This PC:        http://localhost:8000   (use this one: mic and notifications need it)"
if ($lan) { Write-Host "  Other devices:  http://${lan}:8000  (chat/tasks work; mic & notifications need HTTPS there)" }
Start-Process "http://localhost:8000"
& $py -m uvicorn --factory app.main:create_app --app-dir (Join-Path $root "backend") --host 0.0.0.0 --port 8000
