$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$venvPython = Join-Path $projectRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $venvPython)) {
    Write-Host "Virtual environment not found: $venvPython" -ForegroundColor Red
    Write-Host "Run: py -3.11 -m venv .venv" -ForegroundColor Yellow
    exit 1
}

Set-Location $projectRoot

Write-Host ""
Write-Host "Starting Hormozi Advisor Telegram bot (long polling)" -ForegroundColor Green
Write-Host ""

& $venvPython -m src.telegram_bot --collection hormozi --persist-dir .chroma
