<#
.SYNOPSIS
    Quick dev runner: start the backend locally with auto-reload.
#>

[CmdletBinding()]
param(
    [int]$Port = 55601,
    [string]$Host = "127.0.0.1"
)

$BackendDir = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $BackendDir

Write-Host "=== ClipForge backend dev (port $Port) ===" -ForegroundColor Cyan
python -m clipforge_backend --host $Host --port $Port --log-level INFO
