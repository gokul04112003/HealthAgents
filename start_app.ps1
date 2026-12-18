# Launch both FastAPI backend (port 8000) and Vite React frontend (port 5173)
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Write-Host "Starting MedFlow AI Backend on http://127.0.0.1:8000 ..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$root'; .venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload"

Write-Host "Starting MedFlow AI Frontend on http://localhost:5173 ..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$root\frontend'; npm run dev"
