$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$venvPython = Join-Path $projectRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $venvPython)) {
    Write-Host "Virtual environment not found: $venvPython" -ForegroundColor Red
    exit 1
}

Set-Location $projectRoot

& $venvPython -m src.merge_transcript_corpora @args
