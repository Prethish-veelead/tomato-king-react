#!/usr/bin/env pwsh
# start.ps1 — Launch both backend and frontend in separate terminal windows

Write-Host "=== TomatoKing Extractor ===" -ForegroundColor Red

# Check if uvicorn is available
if (-not (Get-Command uvicorn -ErrorAction SilentlyContinue)) {
    Write-Host "[!] uvicorn not found. Run: pip install fastapi uvicorn[standard] python-multipart" -ForegroundColor Yellow
    exit 1
}

# Check if node is available
if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    Write-Host "[!] Node.js not found. Install from https://nodejs.org" -ForegroundColor Yellow
    exit 1
}

$root = Split-Path -Parent $MyInvocation.MyCommand.Path

# Copy python modules if not already present
$reactDir   = Join-Path (Split-Path -Parent $root) "react"
$backendDir = Join-Path $root "backend"
$modules    = @("extractor.py","invoice_parser.py","signature_extractor.py","excel_writer.py","ai_extractor.py")

foreach ($m in $modules) {
    $src  = Join-Path $reactDir $m
    $dest = Join-Path $backendDir $m
    if ((Test-Path $src) -and -not (Test-Path $dest)) {
        Copy-Item $src $dest
        Write-Host "  Copied $m -> backend/" -ForegroundColor DarkGray
    }
}

# Start backend
$backendCmd = "cd '$backendDir'; uvicorn main:app --reload --port 8000"
Start-Process powershell -ArgumentList "-NoExit", "-Command", $backendCmd -WindowStyle Normal

Start-Sleep -Seconds 2

# Install frontend deps if needed
$nodeModules = Join-Path $root "frontend\node_modules"
if (-not (Test-Path $nodeModules)) {
    Write-Host "Installing frontend dependencies..." -ForegroundColor Cyan
    Push-Location (Join-Path $root "frontend")
    npm install
    Pop-Location
}

# Start frontend
$frontendCmd = "cd '$(Join-Path $root 'frontend')'; npm run dev"
Start-Process powershell -ArgumentList "-NoExit", "-Command", $frontendCmd -WindowStyle Normal

Write-Host ""
Write-Host "  Backend  → http://localhost:8000" -ForegroundColor Green
Write-Host "  Frontend → http://localhost:5173" -ForegroundColor Green
Write-Host ""
Write-Host "Opening browser in 3s..." -ForegroundColor DarkGray
Start-Sleep -Seconds 3
Start-Process "http://localhost:5173"
