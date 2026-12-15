Write-Host "Iniciando NM Health AI (API FastAPI + Portal Web Next.js)..." -ForegroundColor Cyan

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$apiDir = Join-Path $root "apps\api"
$webDir = Join-Path $root "apps\web"

Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$apiDir'; .\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$webDir'; npm run dev"

Write-Host "Backend API:  http://localhost:8000/docs" -ForegroundColor Green
Write-Host "Portal Web:   http://localhost:3000" -ForegroundColor Green
