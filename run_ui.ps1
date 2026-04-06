$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$venvPython = Join-Path $projectRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $venvPython)) {
    Write-Host "Virtual environment not found: $venvPython" -ForegroundColor Red
    Write-Host "Run: py -3.11 -m venv .venv" -ForegroundColor Yellow
    exit 1
}

Set-Location $projectRoot

$hostName = "127.0.0.1"
$port = 7860

Write-Host ""
Write-Host "Starting Hormozi Advisor UI" -ForegroundColor Green
Write-Host "URL: http://${hostName}:$port" -ForegroundColor Cyan
Write-Host ""

& $venvPython -m src.ui --host $hostName --port $port --collection hormozi --persist-dir .chroma
