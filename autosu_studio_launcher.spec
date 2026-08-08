# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for AutoSu Studio launcher.

This produces a small (~10-15 MB) AutoSuStudio.exe that locates a bundled
.venv next to it and runs main.py. The heavy ML stack (whisper, torch,
transformers) stays in the venv — not bundled into the exe — which keeps
build time fast and produces a portable launcher that works on any
machine where dist_exe/ is intact.

Use this instead of `autosu_studio.spec` when you want a hybrid
distribution: AutoSuStudio.exe + dist_exe/ folder.
"""
from pathlib import Path

block_cipher = None

hiddenimports = []

excludes = [
    # Keep the launcher small — no heavy ML stack.
    "torch", "whisper", "transformers", "faster_whisper",
    "numpy", "scipy", "pandas", "matplotlib",
    "PIL", "Pillow", "cv2",
    "PyQt5", "PyQt6", "PySide2", "PySide6",
    "tkinter",
    "fastapi", "uvicorn", "pydantic", "bcrypt", "jwt",
    "httpx", "requests",
]

a = Analysis(
    ["launcher_exe.py"],
    pathex=["."],
    binaries=[],
    datas=[],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="AutoSuStudio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
