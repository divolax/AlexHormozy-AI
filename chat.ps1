param(
    [string]$Collection = "hormozi",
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

$mode = "standard"
$collection = $Collection
$persistDir = $PersistDir

function Show-Help {
    Write-Host ""
    Write-Host "Commands:" -ForegroundColor Cyan
    Write-Host "  ask <question>   Ask a question directly"
    Write-Host "  mode             Change mode (quick / standard / deep)"
    Write-Host "  help             Show commands"
    Write-Host "  exit             Quit chat"
    Write-Host ""
}

function Select-Mode {
    while ($true) {
        Write-Host ""
        Write-Host "Choose mode:" -ForegroundColor Cyan
        Write-Host "  1. quick     - cheapest, short answers"
        Write-Host "  2. standard  - best default"
        Write-Host "  3. deep      - more detail, higher cost"
        $choice = Read-Host "Enter 1, 2, or 3"
        switch ($choice.Trim()) {
            "1" { return "quick" }
            "2" { return "standard" }
            "3" { return "deep" }
            default { Write-Host "Invalid choice. Try again." -ForegroundColor Yellow }
        }
    }
}

Write-Host ""
Write-Host "Hormozi Advisor Chat" -ForegroundColor Green
Write-Host "Project: $projectRoot"
$mode = Select-Mode
Write-Host "Mode: $mode" -ForegroundColor Green
Show-Help

while ($true) {
    Write-Host ""
    $inputText = Read-Host "[$mode] Enter question"
    if ($null -eq $inputText) {
        continue
    }

    $trimmed = $inputText.Trim()
    if ($trimmed -eq "") {
        continue
    }

    switch -Regex ($trimmed) {
        "^(exit|quit)$" {
            Write-Host "Bye."
            break
        }
        "^help$" {
            Show-Help
            continue
        }
        "^mode$" {
            $mode = Select-Mode
            Write-Host "Mode changed to: $mode" -ForegroundColor Green
            continue
        }
        "^ask\s+(.+)$" {
            $question = $Matches[1].Trim()
        }
        default {
            $question = $trimmed
        }
    }

    Write-Host ""
    Write-Host "Thinking..." -ForegroundColor DarkCyan
    & $venvPython -m src.ask --question $question --mode $mode --collection $collection --persist-dir $persistDir
}
