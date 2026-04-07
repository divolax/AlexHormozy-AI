param(
    [switch]$Login,
    [string]$InputPath = "data/videos.free1000.jsonl",
    [string]$OutputPath = "data/transcripts.free1000.jsonl",
    [string]$ProfileDir = ".browser-profiles/youtube-harvester",
    [int]$Limit = 0,
    [switch]$Resume,
    [switch]$OnlyFailed,
    [switch]$RefreshExisting,
    [int]$BatchSize = 25,
    [int]$CooldownEvery = 10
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

$arguments = @("-m", "src.ingest_transcripts_browser", "--profile-dir", $ProfileDir)

if ($Login) {
    $arguments += "--login"
} else {
    $arguments += @("--input", $InputPath, "--output", $OutputPath, "--batch-size", "$BatchSize", "--cooldown-every", "$CooldownEvery")
    if ($Limit -gt 0) {
        $arguments += @("--limit", "$Limit")
    }
    if ($Resume) {
        $arguments += "--resume"
    }
    if ($OnlyFailed) {
        $arguments += "--only-failed"
    }
    if ($RefreshExisting) {
        $arguments += "--refresh-existing"
    }
}

Write-Host ""
Write-Host "Starting YouTube browser transcript harvester" -ForegroundColor Green
Write-Host "Profile: $ProfileDir" -ForegroundColor Cyan
if ($Login) {
    Write-Host "Mode: login" -ForegroundColor Yellow
} else {
    Write-Host "Input: $InputPath" -ForegroundColor Cyan
    Write-Host "Output: $OutputPath" -ForegroundColor Cyan
}
Write-Host ""

& $venvPython @arguments
