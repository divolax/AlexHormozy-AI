$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $projectRoot

& ".\chat.ps1" -Collection "hormozi_mixed_trial" -PersistDir ".chroma"
