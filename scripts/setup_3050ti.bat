@echo off
REM ============================================================
REM AutoSu Studio — RTX 3050 Ti setup script (Windows 11)
REM ============================================================
REM Purpose: provision a fresh Windows install with CUDA + Python
REM          + dependencies configured for an RTX 3050 Ti (4 GB).
REM
REM Usage:   scripts\setup_3050ti.bat
REM
REM What it does:
REM   1. Verifies NVIDIA GPU + driver
REM   2. Checks Python 3.10/3.11 availability
REM   3. Creates .venv, installs requirements
REM   4. Installs torch + CUDA 11.8 build
REM   5. Installs whisper + transformers + soundfile
REM   6. Seeds .env from .env.3050ti.example
REM   7. Creates data/ tree
REM   8. Initialises SQLite DB
REM   9. Runs verify_vram.py to confirm GPU is detected
REM  10. Prints next steps
REM ============================================================

setlocal EnableDelayedExpansion
chcp 65001 >nul

echo.
echo ============================================================
echo  AutoSu Studio — RTX 3050 Ti setup
echo ============================================================
echo.

REM ---- 1. Check GPU ----
echo [1/10] Checking NVIDIA GPU...
where nvidia-smi >nul 2>&1
if errorlevel 1 (
    echo  ^^! WARNING: nvidia-smi not found in PATH.
    echo            Install NVIDIA driver from https://www.nvidia.com/Download/index.aspx
    echo            Continuing anyway — engine will fail at runtime without GPU.
) else (
    echo  GPU info:
    nvidia-smi --query-gpu=name,memory.total,driver_version,compute_cap --format=csv,noheader
    echo.
    echo  Expected: NVIDIA GeForce RTX 3050 Ti Laptop GPU, 4096 MiB, driver ^>= 555
    echo.
)

REM ---- 2. Check Python ----
echo [2/10] Checking Python 3.10/3.11...
set PYTHON_EXE=
for %%V in (3.11 3.10 3.12) do (
    for /f "tokens=*" %%i in ('py -%%V -c "import sys; print(sys.executable)" 2^>nul') do (
        if not errorlevel 1 (
            set PYTHON_EXE=%%i
            set PYTHON_VERSION=%%V
            goto :python_found
        )
    )
)
where python >nul 2>&1
if errorlevel 1 (
    echo  ^^! Python not found. Install Python 3.11 from https://www.python.org/downloads/
    echo            Make sure to check "Add Python to PATH" during install.
    exit /b 1
)
for /f "tokens=*" %%i in ('python -c "import sys; print(sys.executable)"') do (
    set PYTHON_EXE=%%i
)
for /f "tokens=*" %%i in ('python -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"') do (
    set PYTHON_VERSION=%%i
)
:python_found
echo  Found Python !PYTHON_VERSION! at !PYTHON_EXE!
echo.

REM ---- 3. Create venv ----
echo [3/10] Creating virtual environment .venv...
if exist .venv\Scripts\python.exe (
    echo  .venv already exists. Skipping creation.
) else (
    "!PYTHON_EXE!" -m venv .venv
    if errorlevel 1 (
        echo  ^^! Failed to create venv
        exit /b 1
    )
)
set VENV_PY=.venv\Scripts\python.exe
echo.

REM ---- 4. Upgrade pip ----
echo [4/10] Upgrading pip + setuptools + wheel...
"!VENV_PY!" -m pip install --upgrade pip setuptools wheel --quiet
if errorlevel 1 (
    echo  ^^! pip upgrade failed
    exit /b 1
)
echo.

REM ---- 5. Install requirements ----
echo [5/10] Installing requirements.txt...
"!VENV_PY!" -m pip install -r requirements.txt --quiet
if errorlevel 1 (
    echo  ^^! requirements.txt install failed
    exit /b 1
)
echo.

REM ---- 6. Install torch + CUDA 11.8 ----
echo [6/10] Installing PyTorch (CUDA 11.8 build)...
"!VENV_PY!" -m pip install torch==2.1.0 --index-url https://download.pytorch.org/whl/cu118 --quiet
if errorlevel 1 (
    echo  ^^! torch install failed
    echo     Try: !VENV_PY! -m pip install torch --index-url https://download.pytorch.org/whl/cu118
    exit /b 1
)
echo.

REM ---- 7. Install whisper + transformers + soundfile ----
echo [7/10] Installing openai-whisper + transformers + soundfile + librosa...
"!VENV_PY!" -m pip install openai-whisper transformers soundfile librosa --quiet
if errorlevel 1 (
    echo  ^^! whisper/transformers install failed
    exit /b 1
)
echo.

REM ---- 8. Seed .env ----
echo [8/10] Seeding .env from .env.3050ti.example...
if exist .env (
    echo  .env already exists. Skipping.
) else (
    if not exist .env.3050ti.example (
        echo  ^^! .env.3050ti.example not found. Run from project root.
        exit /b 1
    )
    copy .env.3050ti.example .env >nul
    echo  .env created. Edit to set MINIMAX_API_KEY if you have an AI polish key.
)
echo.

REM ---- 9. Create data dirs + init DB ----
echo [9/10] Creating data/ tree + initialising SQLite DB...
if not exist data mkdir data
if not exist data\uploads mkdir data\uploads
if not exist data\outputs mkdir data\outputs
if not exist data\cache mkdir data\cache
if not exist models mkdir models
if not exist models\whisper mkdir models\whisper
if not exist models\pathumma mkdir models\pathumma
"!VENV_PY!" scripts\init_db.py
if errorlevel 1 (
    echo  ^^! init_db.py failed
    exit /b 1
)
echo.

REM ---- 10. Verify VRAM ----
echo [10/10] Verifying GPU detection via verify_vram.py...
"!VENV_PY!" verify_vram.py
if errorlevel 1 (
    echo.
    echo  ^^! verify_vram.py returned non-zero. Check GPU/driver installation.
) else (
    echo.
    echo  GPU is detected. Engine should run.
)
echo.

REM ---- Done ----
echo ============================================================
echo  Setup complete!
echo ============================================================
echo.
echo Next steps:
echo   1. Edit .env and set MINIMAX_API_KEY (optional, for AI polish)
echo   2. Download Pathumma weights from https://huggingface.co/nectec/Pathumma-whisper-th-large-v3
echo      and place in models\pathumma\
echo   3. Start the server:
echo         .venv\Scripts\python.exe main.py
echo      or for browser-launching:
echo         .venv\Scripts\python.exe launcher.py
echo   4. Open http://localhost:55501
echo.
echo See docs\RTX_3050_TI.md for VRAM tuning, mode recommendations,
echo troubleshooting, and benchmark numbers.
echo.
endlocal
