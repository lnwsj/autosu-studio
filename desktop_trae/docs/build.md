# ClipForge — Build Guide

> How to produce a portable single .exe that bundles the FastAPI backend.

## Prerequisites

| Tool | Version | Used for |
|---|---|---|
| Python | 3.10+ | running backend locally + PyInstaller |
| pip | latest | installing deps |
| Node.js | 18+ | Vite frontend build |
| Rust | 1.70+ | Tauri shell compilation |
| cargo-tauri | latest | `cargo tauri build` |
| ffmpeg | any 4.x+ | audio + burn (system binary, not bundled by default) |
| (Optional) CUDA toolkit | 11.8+ or 12.x | GPU Whisper acceleration |

### Install Rust + cargo-tauri (one-time)

```powershell
# Install Rust
winget install Rustlang.Rustup
rustup default stable

# Install tauri-cli
cargo install tauri-cli --version "^2.0"
```

### Install PyInstaller + Playwright (for testing)

```powershell
python -m pip install pyinstaller playwright pytest pytest-asyncio
python -m playwright install chromium
```

---

## Stage 1 — Backend sidecar

### What it does

Compiles the FastAPI backend (`clipforge_backend/`) into a single standalone `.exe` using PyInstaller, then copies it into `src-tauri/binaries/` with the Tauri 2 expected naming convention: `<name>-<triple>.exe`.

### Run

```powershell
cd desktop_trae
.\backend\scripts\build_sidecar.ps1
```

### What happens

1. Creates `.venv-cf\` virtualenv (if missing)
2. Installs `requirements.txt` + `pyinstaller`
3. Runs PyInstaller with `--onefile --collect-submodules faster_whisper pythainlp --hidden-import uvicorn.*`
4. Renames `dist\clipforge-backend.exe` → `src-tauri\binaries\clipforge-backend-x86_64-pc-windows-msvc.exe`

### Options

```powershell
.\backend\scripts\build_sidecar.ps1 -VenvDir "C:\my-venv"  # custom venv path
.\backend\scripts\build_sidecar.ps1 -SkipInstall             # skip pip install
```

### Expected output

- `src-tauri\binaries\clipforge-backend-x86_64-pc-windows-msvc.exe` (~150-200 MB)

### Verify

```powershell
.\src-tauri\binaries\clipforge-backend-x86_64-pc-windows-msvc.exe --port 55601
# → should boot on port 55601 without Python installed
```

### Troubleshooting

| Error | Fix |
|---|---|
| `ModuleNotFoundError: No module named 'uvicorn'` | Add `--hidden-import uvicorn.loops.auto` etc. |
| `pythainlp corpus not found` | Add `--collect-data pythainlp` |
| `faster_whisper assets missing` | Add `--collect-submodules faster_whisper` |
| exe is huge (>300 MB) | Use `--exclude-module tkinter --exclude-module test` |

---

## Stage 2 — Frontend bundle

### What it does

Vite builds the SPA in `src/` → static files in `dist/` (which `tauri.conf.json` points to via `frontendDist`).

### Run

```powershell
cd desktop_trae\src
npm install   # first time only
npm run build
```

### Expected output

```
dist/
├── index.html                       ~5.5 KB
├── assets/
│   ├── index-[hash].css             ~6.8 KB
│   └── index-[hash].js              ~9.5 KB
```

Total gzipped: ~8 KB

### Dev mode (live reload)

```powershell
cd desktop_trae\src
npm run dev
# → http://127.0.0.1:5183/ (with proxy → :55601 backend)
```

---

## Stage 3 — Tauri shell

### What it does

Compiles the Rust shell (`src-tauri/`) into a Windows GUI executable that:
1. Locates the bundled sidecar (`clipforge-backend-x86_64-pc-windows-msvc.exe`)
2. Spawns it on a free port starting at 55601
3. Opens a WebView2 window pointing at `http://127.0.0.1:{port}`

### Run

```powershell
cd desktop_trae\src-tauri
cargo tauri build --bundles nsis
```

### Expected output

```
src-tauri\target\release\
├── clipforge.exe                              # portable single .exe (~30 MB)
└── bundle\
    └── nsis\
        └── ClipForge_0.1.0_x64-setup.exe      # NSIS installer (~30 MB)
```

The `clipforge.exe` is **self-contained**: Tauri embeds the sidecar binary, frontend, and WebView2 runtime loader. User just double-clicks to run.

### Options

```powershell
cargo tauri build --bundles none              # only clipforge.exe, no installer
cargo tauri build --bundles msi              # MSI installer instead of NSIS
cargo tauri build --debug                    # debug build (slower, larger)
```

### Dev mode (live reload)

```powershell
cd desktop_trae\src-tauri
cargo tauri dev
# → Tauri window opens, frontend reloads on file change, backend auto-restarts
```

---

## One-shot build

```powershell
cd desktop_trae
.\build_all.ps1
```

Runs Stage 1 → 2 → 3 in sequence. ~10-15 min on first run (downloading + compiling Rust deps).

Options:
```powershell
.\build_all.ps1 -SkipTauri        # only build sidecar + frontend
.\build_all.ps1 -SkipInstall      # don't pip install / npm install
```

---

## Manual packaging (portable ZIP)

If you want a true portable ZIP instead of an installer:

```powershell
# After cargo tauri build
$src = "src-tauri\target\release"
$dst = "ClipForge-portable-0.1.0.zip"
Compress-Archive -Path "$src\clipforge.exe", "$src\resources" -DestinationPath $dst
```

Users unzip → double-click `clipforge.exe` → done.

---

## Cross-platform

Currently only Windows build is verified. To add other platforms:

| Platform | Triple suffix | Notes |
|---|---|---|
| Windows | `x86_64-pc-windows-msvc.exe` | Verified |
| macOS | `x86_64-apple-darwin` (Intel) or `aarch64-apple-darwin` (M1) | Need Mac to build |
| Linux | `x86_64-unknown-linux-gnu` | Need GLIBC version pinning |

Tauri supports cross-build via `cargo tauri build --target ...`. PyInstaller must be run separately on each platform.

---

## CI/CD suggestions

For automated builds, run on each push to main:

```yaml
# .github/workflows/build.yml
name: Build
on: [push]
jobs:
  build:
    runs-on: windows-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: '3.11' }
      - uses: actions/setup-node@v4
        with: { node-version: '20' }
      - uses: dtolnay/rust-toolchain@stable
      - run: cd desktop_trae && pip install -r backend/requirements.txt pyinstaller
      - run: cd desktop_trae/backend && python -m PyInstaller ... (or use build_sidecar.ps1)
      - run: cd desktop_trae/src && npm ci && npm run build
      - run: cd desktop_trae/src-tauri && cargo tauri build --bundles nsis
      - uses: actions/upload-artifact@v4
        with:
          name: clipforge-windows
          path: desktop_trae/src-tauri/target/release/bundle/nsis/
```

---

## Size optimization

| What | Default | How to reduce |
|---|---|---|
| Backend sidecar | ~150-200 MB | `--exclude-module`, UPX compression |
| Tauri shell | ~30 MB | Already minimal |
| Frontend | ~8 KB gzipped | Already minimal |
| ffmpeg (system) | 0 (not bundled) | Add ~80 MB if you bundle |
| Whisper models | 0 (downloaded on demand) | `tiny`=75 MB, `small`=1.5 GB, `medium`=5 GB |

Total portable .exe without ffmpeg: **~180-230 MB**.

---

## Verify the build

After `cargo tauri build`:

```powershell
# 1. Copy clipforge.exe to a clean folder (no Python, no deps)
$dst = "C:\test-portable"
New-Item -ItemType Directory -Path $dst -Force
Copy-Item "src-tauri\target\release\clipforge.exe" $dst

# 2. Run it
& "$dst\clipforge.exe"

# 3. Verify in another terminal:
curl.exe http://127.0.0.1:55601/healthz
# → {"status":"ok"}
```

If the exe starts, spawns the backend (visible in Process Explorer), and shows the ClipForge window — the build is successful.
