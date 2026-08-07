# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for AutoSu Studio — single-file portable .exe."""
from pathlib import Path

block_cipher = None

# ---------------------------------------------------------------------------
# Hidden imports
# ---------------------------------------------------------------------------
# These are dynamically imported at runtime, so PyInstaller can't find them
# automatically. The list focuses on what is reachable WITHOUT the heavy ML
# stack (whisper/torch/transformers are lazy-loaded behind try/except — the
# engine will work without them, but the Whisper transcription path won't).
hiddenimports = [
    # FastAPI / Starlette plumbing
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    # Pydantic-settings env sources
    "pydantic_settings.sources.providers.env",
    "pydantic_settings.sources.providers.secrets",
    # Auth libs
    "bcrypt",
    "jwt",
    # Our internal app package + ALL its submodules.
    # (PyInstaller analysis is entry-point driven; listing explicitly avoids
    # missing-module errors for subpackages that aren't imported at the top
    # of launcher.py.)
    "app",
    "app.__init__",
    "app.config",
    "app.db",
    "app.deps",
    "app.security",
    "app.realtime",
    "app.main",
    "app.routers.api_tokens",
    "app.routers.auth",
    "app.routers.autosu",
    "app.routers.dashboard",
    "app.routers.gallery",
    "app.routers.health",
    "app.routers.jobs",
    "app.routers.normalize",
    "app.routers.preflight",
    "app.routers.preview",
    "app.routers.uploads",
    "app.routers.ws",
    "app.services.auth_service",
    "app.services.autosu_service",
    "app.services.job_service",
    "app.workers.job_worker",
    "app.models.user",
    "app.models.auth",
    "app.models.autosu",
    "app.models.job",
    "app.models.api_token",
    "app.models.__init__",
    # Lazy-imported engine internals (always imported by app code)
    "app.core._compat",
    "app.core.autosu_settings",
    "app.core.ffmpeg",
    "app.core.ffmpeg_guard",
    "app.core.autosu_engine",
    "app.core.normalize_engine",
    "app.core.normalize_settings",
]

# ---------------------------------------------------------------------------
# Data files
# ---------------------------------------------------------------------------
datas = [
    # (source_dir, dest_dir_in_bundle)
    ("static", "static"),
    ("bin", "bin"),
]

# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
a = Analysis(
    ["launcher.py"],
    pathex=["."],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Heavy ML stack — keep the exe small. The engine falls back to
        # ffmpeg-only when these are missing, which still works for any
        # template preview / preflight path.
        "torch",
        "whisper",
        "transformers",
        "faster_whisper",
        "stable_whisper",
        "pythainlp",
        "librosa",
        "soundfile",
        "numpy.distutils",
        "matplotlib",
        "scipy",
        "pandas",
        "PIL.ImageQt",
        "PyQt5",
        "PyQt6",
        "PySide2",
        "PySide6",
        "tkinter",
    ],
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
    upx=False,                # UPX off — saves a lot of build time and is unreliable
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,             # keep console so the user sees the URL banner
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    # icon="static/favicon.ico",   # uncomment if you add an icon
)
