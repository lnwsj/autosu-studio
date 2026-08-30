<#
.SYNOPSIS
    Build the ClipForge FastAPI backend into a single .exe (PyInstaller)
    and copy it into src-tauri/binaries/ as the Tauri sidecar.

.DESCRIPTION
    1. Installs runtime dependencies if missing
    2. Runs PyInstaller with --onefile --windowed (no console)
    3. Renames + copies the binary to src-tauri/binaries/
       with Tauri 2's expected suffix: <name>-<triple>.exe

.EXAMPLE
    .\scripts\build_sidecar.ps1
    cargo tauri build --bundles none    # in src-tauri/
#>

[CmdletBinding()]
param(
    [string]$VenvDir = "..\.venv-cf",
    [switch]$SkipInstall
)

$ErrorActionPreference = "Stop"
$BackendDir = Resolve-Path (Join-Path $PSScriptRoot "..")
$SidecarDir = Resolve-Path (Join-Path $BackendDir "..\src-tauri\binaries")

# Triple for current platform
$Triple = "x86_64-pc-windows-msvc"
$ExeName = "clipforge-backend-$Triple.exe"

Write-Host "=== ClipForge sidecar build ===" -ForegroundColor Cyan
Write-Host "Backend dir : $BackendDir"
Write-Host "Sidecar dir : $SidecarDir"
Write-Host "Target exe  : $ExeName"

# 1) venv
if (-not (Test-Path $VenvDir)) {
    Write-Host "`n[1/4] Creating venv at $VenvDir ..." -ForegroundColor Yellow
    python -m venv $VenvDir
    if ($LASTEXITCODE -ne 0) { throw "venv creation failed" }
}
$Python = Join-Path $VenvDir "Scripts\python.exe"
if (-not (Test-Path $Python)) { throw "python.exe not found at $Python" }

# 2) deps
if (-not $SkipInstall) {
    Write-Host "`n[2/4] Installing dependencies (this may take a few minutes) ..." -ForegroundColor Yellow
    & $Python -m pip install --upgrade pip | Out-Null
    & $Python -m pip install -r (Join-Path $BackendDir "requirements.txt") | Out-Null
    & $Python -m pip install pyinstaller | Out-Null
}

# 3) PyInstaller
$Spec = "clipforge-backend"
$BuildDir = Join-Path $BackendDir "build"
$DistDir = Join-Path $BackendDir "dist"

Write-Host "`n[3/4] Running PyInstaller ..." -ForegroundColor Yellow
Push-Location $BackendDir
try {
    & $Python -m PyInstaller `
        --name $Spec `
        --onefile `
        --noconfirm `
        --clean `
        --log-level WARN `
        --distpath $DistDir `
        --workpath $BuildDir `
        --specpath $BackendDir `
        --collect-submodules faster_whisper `
        --collect-submodules pythainlp `
        --collect-data pythainlp `
        --hidden-import uvicorn.logging `
        --hidden-import uvicorn.loops `
        --hidden-import uvicorn.loops.auto `
        --hidden-import uvicorn.protocols `
        --hidden-import uvicorn.protocols.http `
        --hidden-import uvicorn.protocols.http.auto `
        --hidden-import uvicorn.protocols.websockets `
        --hidden-import uvicorn.protocols.websockets.auto `
        --hidden-import uvicorn.lifespan `
        --hidden-import uvicorn.lifespan.on `
        (Join-Path "clipforge_backend" "__main__.py")
} finally {
    Pop-Location
}

if (-not (Test-Path (Join-Path $DistDir "$Spec.exe"))) {
    throw "PyInstaller did not produce $Spec.exe"
}

# 4) copy to src-tauri/binaries
Write-Host "`n[4/4] Copying to $SidecarDir\$ExeName ..." -ForegroundColor Yellow
if (-not (Test-Path $SidecarDir)) { New-Item -ItemType Directory -Path $SidecarDir | Out-Null }
Copy-Item -Force (Join-Path $DistDir "$Spec.exe") (Join-Path $SidecarDir $ExeName)

# cleanup
Remove-Item -Recurse -Force $BuildDir -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force $DistDir -ErrorAction SilentlyContinue
Remove-Item -Force (Join-Path $BackendDir "$Spec.spec") -ErrorAction SilentlyContinue

Write-Host "`n✓ Sidecar built: $SidecarDir\$ExeName" -ForegroundColor Green
Write-Host "`nNext steps:"
Write-Host "  cd ..\src-tauri"
Write-Host "  cargo tauri build --bundles none"
