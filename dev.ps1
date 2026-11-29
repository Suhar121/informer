# Development: backend with auto-reload on :8000 and Vite on :5173 (open http://localhost:5173).
$root = $PSScriptRoot
$venv = if ($env:AGENTCALL_VENV) { $env:AGENTCALL_VENV } else { Join-Path $root "backend\.venv" }
$py = Join-Path $venv "Scripts\python.exe"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "& '$py' -m uvicorn --factory app.main:create_app --reload --app-dir '$root\backend' --host 127.0.0.1 --port 8000"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "npm --prefix '$root\frontend' run dev"
