<#
.SYNOPSIS
    One-shot build: frontend + backend sidecar + Tauri portable exe.
#>

[CmdletBinding()]
param(
    [switch]$SkipTauri,
    [switch]$SkipInstall
)

$ErrorActionPreference = "Stop"
$RootDir = Resolve-Path (Join-Path $PSScriptRoot ".")

Write-Host "=== ClipForge full build ===" -ForegroundColor Cyan
Write-Host "Root: $RootDir`n"

# 1. Frontend
Write-Host "[1/3] Building frontend ..." -ForegroundColor Yellow
$SrcDir = Join-Path $RootDir "src"
Push-Location $SrcDir
try {
    if (-not (Test-Path "node_modules")) { npm install --silent | Out-Null }
    npm run build | Out-Null
} finally { Pop-Location }

# 2. Backend sidecar
Write-Host "[2/3] Building backend sidecar ..." -ForegroundColor Yellow
$SidecarScript = Join-Path $RootDir "backend\scripts\build_sidecar.ps1"
& $SidecarScript -SkipInstall:$SkipInstall

# 3. Tauri
if (-not $SkipTauri) {
    Write-Host "[3/3] Building Tauri exe ..." -ForegroundColor Yellow
    $TauriDir = Join-Path $RootDir "src-tauri"
    Push-Location $TauriDir
    try {
        cargo tauri build --bundles nsis
    } finally { Pop-Location }
} else {
    Write-Host "[3/3] Skipped Tauri build (-SkipTauri)" -ForegroundColor DarkGray
}

Write-Host "`n✓ ClipForge build complete" -ForegroundColor Green
Write-Host "Output:"
Write-Host "  src-tauri/target/release/clipforge.exe  (single portable exe)"
Write-Host "  src-tauri/target/release/bundle/nsis/*.exe  (NSIS installer)"
