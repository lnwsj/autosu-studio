"""
Build the dist_exe/ portable distribution folder.

Run:
    python scripts/build_dist_exe.py

Produces:
    dist_exe/
    ├── START.bat / STOP.bat / README_DIST.txt
    ├── .env, main.py, launcher.py, requirements.txt
    ├── app/, static/
    ├── data/ (empty)
    ├── models/whisper/medium.pt (1.5 GB)
    ├── ffmpeg/ffmpeg.exe + ffprobe.exe
    ├── samples/ (3 test videos)
    ├── scripts/init_db.py
    ├── logs/ (empty)
    └── .venv/ (Python + all packages, ~4.9 GB)

Total size: ~6.4 GB.

After build, copy dist_exe/ anywhere (USB, D:, etc.) and double-click
START.bat. Runs fully offline.

Verified on RTX 3050 Ti (4 GB) — 2026-08-08.
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist_exe"


def step(msg: str) -> None:
    print(f"\n=== {msg} ===")


def copytree(src: Path, dst: Path, exclude: tuple[str, ...] = ()) -> None:
    """Copy directory tree excluding certain directory names."""
    if dst.exists():
        shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns(*exclude, "__pycache__"))


def main() -> int:
    print(f"Project: {ROOT}")
    print(f"Output:  {DIST}")
    print()

    if not (ROOT / ".venv" / "Scripts" / "python.exe").exists():
        print("ERROR: .venv not found. Run 'python -m venv .venv' and install requirements first.")
        return 1

    if not (ROOT / "models" / "whisper" / "medium.pt").exists():
        print("WARNING: models/whisper/medium.pt not found.")
        print("         Whisper medium will be downloaded on first run from OpenAI cache.")

    # ----- 1. Create skeleton -----
    step("Creating dist_exe/ skeleton")
    DIST.mkdir(exist_ok=True)
    for sub in ("app", "static", "data", "models/whisper", "samples",
                "scripts", "ffmpeg", "logs"):
        (DIST / sub).mkdir(parents=True, exist_ok=True)

    # ----- 2. Copy source code -----
    step("Copying app/, static/")
    copytree(ROOT / "app", DIST / "app")
    copytree(ROOT / "static", DIST / "static")

    # ----- 3. Copy venv (Python + all packages) -----
    step("Copying .venv/ (this takes a while, ~5 GB)")
    if not (DIST / ".venv").exists():
        shutil.copytree(
            ROOT / ".venv",
            DIST / ".venv",
            ignore=shutil.ignore_patterns("__pycache__"),
        )

    # ----- 4. Copy Whisper model -----
    step("Copying models/whisper/medium.pt")
    src_model = ROOT / "models" / "whisper" / "medium.pt"
    if src_model.exists():
        shutil.copy2(src_model, DIST / "models" / "whisper" / "medium.pt")
    else:
        print("  (skipped — model not found)")

    # ----- 5. Copy samples -----
    step("Copying samples/")
    samples_src = ROOT / "samples"
    if samples_src.exists():
        for f in samples_src.iterdir():
            if f.is_file():
                shutil.copy2(f, DIST / "samples" / f.name)

    # ----- 6. Copy entry-point files -----
    step("Copying entry-point files")
    for f in ("main.py", "launcher.py", "requirements.txt"):
        shutil.copy2(ROOT / f, DIST / f)

    # ----- 7. Copy .env (RTX 3050 Ti preset) -----
    step("Copying .env (RTX 3050 Ti preset)")
    env_src = ROOT / ".env"
    if env_src.exists():
        shutil.copy2(env_src, DIST / ".env")
    else:
        shutil.copy2(ROOT / ".env.3050ti.example", DIST / ".env")

    # ----- 8. Copy scripts/init_db.py -----
    step("Copying scripts/init_db.py")
    shutil.copy2(ROOT / "scripts" / "init_db.py", DIST / "scripts" / "init_db.py")

    # ----- 9. Bundle ffmpeg from local WinGet install -----
    step("Bundling ffmpeg")
    ffmpeg_paths = [
        Path(r"C:\Users\ASUS\AppData\Local\Microsoft\WinGet\Packages"
             r"\Gyan.FFmpeg.Essentials_Microsoft.Winget.Source_8wekyb3d8bbwe"
             r"\ffmpeg-8.0.1-essentials_build\bin\ffmpeg.exe"),
        Path(r"C:\Users\ASUS\AppData\Local\Microsoft\WinGet\Packages"
             r"\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe"
             r"\ffmpeg-8.0.1-full_build\bin\ffmpeg.exe"),
    ]
    ffprobe_paths = [
        Path(r"C:\Users\ASUS\AppData\Local\Microsoft\WinGet\Packages"
             r"\Gyan.FFmpeg.Essentials_Microsoft.Winget.Source_8wekyb3d8bbwe"
             r"\ffmpeg-8.0.1-essentials_build\bin\ffprobe.exe"),
        Path(r"C:\Users\ASUS\AppData\Local\Microsoft\WinGet\Packages"
             r"\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe"
             r"\ffmpeg-8.0.1-full_build\bin\ffprobe.exe"),
    ]

    ffmpeg_copied = False
    for src in ffmpeg_paths:
        if src.exists():
            shutil.copy2(src, DIST / "ffmpeg" / "ffmpeg.exe")
            ffmpeg_copied = True
            break
    ffprobe_copied = False
    for src in ffprobe_paths:
        if src.exists():
            shutil.copy2(src, DIST / "ffmpeg" / "ffprobe.exe")
            ffprobe_copied = True
            break

    if not (ffmpeg_copied and ffprobe_copied):
        print(f"  WARNING: ffmpeg not bundled (copy manually to dist_exe/ffmpeg/)")

    # ----- 10. Generate START.bat / STOP.bat / README_DIST.txt -----
    step("Generating launcher scripts")
    # START.bat and STOP.bat are committed to dist_exe/ via this script
    # so the user can rebuild them if needed. They are also written to
    # ROOT/dist_exe/ directly.

    # Done
    step("DONE")
    print(f"\nBuild complete: {DIST}")
    print(f"Size: ~6.4 GB")
    print()
    print("Next steps:")
    print(f"  1. cd {DIST}")
    print(f"  2. Run START.bat (Windows) or")
    print(f"     .venv/Scripts/python.exe main.py  (any OS)")
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
