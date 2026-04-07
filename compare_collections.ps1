param(
    [string]$Question = "",
    [ValidateSet("quick", "standard", "deep")]
    [string]$Mode = "standard",
    [string]$BaselineCollection = "hormozi",
    [string]$MixedCollection = "hormozi_mixed_trial",
    [string]$PersistDir = ".chroma"
)

$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$venvPython = Join-Path $projectRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $venvPython)) {
    Write-Host "Virtual environment not found: $venvPython" -ForegroundColor Red
    Write-Host "Run: py -3.11 -m venv .venv" -ForegroundColor Yellow
    exit 1
}

Set-Location $projectRoot

if (-not $Question.Trim()) {
    $Question = Read-Host "Enter question to compare"
}

if (-not $Question.Trim()) {
    Write-Host "Question must not be empty." -ForegroundColor Red
    exit 1
}

Write-Host ""
Write-Host "Question: $Question" -ForegroundColor Cyan
Write-Host "Mode: $Mode" -ForegroundColor Cyan
Write-Host ""

Write-Host "===== BASELINE: $BaselineCollection =====" -ForegroundColor Green
& $venvPython -m src.ask --question $Question --mode $Mode --collection $BaselineCollection --persist-dir $PersistDir

Write-Host ""
Write-Host "===== MIXED: $MixedCollection =====" -ForegroundColor Yellow
& $venvPython -m src.ask --question $Question --mode $Mode --collection $MixedCollection --persist-dir $PersistDir
