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

Write-Host "Agent Call is running at http://localhost:8000  (Ctrl+C to stop)"
Start-Process "http://localhost:8000"
& $py -m uvicorn --factory app.main:create_app --app-dir (Join-Path $root "backend") --host 127.0.0.1 --port 8000
