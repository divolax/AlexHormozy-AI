param(
    [Parameter(Mandatory = $true)]
    [string]$TargetPath,
    [string]$BackupPath = "",
    [switch]$List
)

$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$venvPython = Join-Path $projectRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $venvPython)) {
    Write-Host "Virtual environment not found: $venvPython" -ForegroundColor Red
    exit 1
}

Set-Location $projectRoot

$arguments = @("-m", "src.restore_jsonl_backup", "--target", $TargetPath)
if ($BackupPath) {
    $arguments += @("--backup", $BackupPath)
}
if ($List) {
    $arguments += "--list"
}

& $venvPython @arguments
