"""Build script — wraps PyInstaller and keeps the spec + build dirs in repo.

Default: builds the **launcher** exe (small ~7 MB). The launcher expects a
bundled dist_exe/ folder next to it that contains the .venv, models, ffmpeg,
etc. See docs/DIST_EXE.md.

Usage:
    python build_onefile.py                 # builds launcher (default)
    python build_onefile.py --full          # builds fat exe (1.5+ GB, all-in-one)
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SPEC = ROOT / "autosu_studio_launcher.spec"
SPEC_FULL = ROOT / "autosu_studio.spec"
BIN = ROOT / "bin"

# Where to fetch a portable ffmpeg build when bin/ is empty.
# BtbN/FFmpeg-Builds GPL static builds (~80 MB) — works on any Windows machine.
FFMPEG_WIN_URL = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip"


def ensure_ffmpeg() -> bool:
    """Make sure bin/ffmpeg.exe + bin/ffprobe.exe exist. Downloads if missing."""
    BIN.mkdir(parents=True, exist_ok=True)
    ff = BIN / ("ffmpeg.exe" if sys.platform == "win32" else "ffmpeg")
    fp = BIN / ("ffprobe.exe" if sys.platform == "win32" else "ffprobe")
    if ff.exists() and fp.exists():
        print(f"[ok] ffmpeg already in {BIN}")
        return True
    if sys.platform != "win32":
        # On Linux/macOS, assume the user has ffmpeg installed system-wide.
        import shutil as _sh
        if _sh.which("ffmpeg") and _sh.which("ffprobe"):
            print("[ok] ffmpeg found on PATH")
            return True
        print("ERROR: please install ffmpeg + ffprobe via your package manager.", file=sys.stderr)
        return False
    # Download BtbN GPL build
    print("[..] downloading ffmpeg (~80 MB)...")
    zip_path = ROOT / "_ffmpeg_tmp.zip"
    try:
        urllib.request.urlretrieve(FFMPEG_WIN_URL, zip_path)
    except Exception as exc:
        print(f"ERROR: failed to download ffmpeg: {exc}", file=sys.stderr)
        return False
    print("[..] extracting...")
    with zipfile.ZipFile(zip_path) as zf:
        for member in zf.namelist():
            base = Path(member).name
            if base in {"ffmpeg.exe", "ffprobe.exe"}:
                with zf.open(member) as src, (BIN / base).open("wb") as dst:
                    dst.write(src.read())
                print(f"  extracted {base}")
    zip_path.unlink()
    return ff.exists() and fp.exists()


def main() -> int:
    full = "--full" in sys.argv
    spec = SPEC_FULL if full else SPEC
    if not spec.exists():
        print(f"spec not found: {spec}", file=sys.stderr)
        return 2
    if not ensure_ffmpeg():
        return 3
    # Clean previous build outputs
    for d in (ROOT / "build", ROOT / "dist"):
        if d.exists():
            print(f"cleaning {d}")
            shutil.rmtree(d)
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", str(spec)]
    print(f"mode: {'FULL (1.5+ GB)' if full else 'launcher (~7 MB)'}")
    print("running:", " ".join(cmd))
    rc = subprocess.call(cmd, cwd=str(ROOT))
    if rc == 0:
        out = ROOT / "dist" / ("AutoSuStudio.exe" if sys.platform == "win32" else "AutoSuStudio")
        if out.exists():
            size_mb = out.stat().st_size / (1024 * 1024)
            print(f"\n[ok] built {out} ({size_mb:.1f} MB)")
            if not full:
                dist_exe = ROOT / "dist_exe"
                if dist_exe.exists():
                    target = dist_exe / "AutoSuStudio.exe"
                    shutil.copy2(out, target)
                    print(f"[ok] copied to {target}")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
