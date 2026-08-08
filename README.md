# AutoSu Studio

> Upload video → Pick a style → Get back a video with burned-in subtitles. Powered by Whisper + ffmpeg + M3 AI spellfix.

**Live**: [157.85.107.40:55501](http://157.85.107.40:55501) (deployed on VPS)

**Verified on**: RTX 3050 Ti (4 GB) — see [docs/TEST_RESULTS_3050TI.md](docs/TEST_RESULTS_3050TI.md) for end-to-end test results.

## Features

- 🎬 **21 subtitle templates** — default, outline, yellow_pop, neon, blue_glow, box, sticker, green_pop, karaoke, luxury_gold, comic_burst, red_alert, purple_punch, cyan_ice, orange_sale, white_shadow, black_label, retro_pixel, soft_pastel, lime_pop, random_mix
- 🤖 **5 backend engines** — tiny, base, small, medium, large-v3 (selected via 3 user-facing modes: accuracy/speed/auto)
- 🇹🇭 **Thai-specialized ASR** — Pathumma (HF Transformers, large-v3 fine-tune) for `accuracy` mode
- 🇹🇭 **Thai syllable chunking** — pythainlp syllable_tokenize (with newmm + char-split fallbacks)
- 🧠 **AI polish** — applied transparently before burn (skipped if no API key)
- 🔧 **Encoder chain fallback** — h264_nvenc → libx264 (NVENC works on RTX 3050 Ti)
- 💾 **Dual DB backend** — SQLite (dev) + MySQL (prod) via pymysql + dbutils.PooledDB
- 🔌 **REST API + Personal Access Tokens** — `Authorization: Bearer asu_xxx` for scripts/CI
- 🌓 **Dark/Light theme**
- 📱 **Mobile responsive**
- 🔐 **JWT auth + cookie session**

## Stack

- **Backend**: FastAPI + uvicorn
- **DB**: MySQL 8 (production) or SQLite (dev)
- **ASR**: openai-whisper (CUDA) + HF transformers Pathumma (Thai-specialized Whisper large-v3)
- **AI**: MiniMax M3 (OpenAI-compat) — for AI polish
- **Burn**: ffmpeg (libx264 + h264_nvenc chain)
- **Frontend**: vanilla HTML/CSS/JS (no build step)

> 🎯 **VRAM-aware engine**: 3 user modes (accuracy / speed / auto) hide the
> internal model. The engine auto-falls-back to a smaller model when free
> VRAM is insufficient. See [MODES.md](MODES.md) and
> [docs/RTX_3050_TI.md](docs/RTX_3050_TI.md) for GPU-specific tuning.

## Quick start

```bash
# Local dev (SQLite)
python -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env  # then edit
.venv/bin/python main.py
# → http://localhost:55501
```

### Onefile EXE launcher (recommended for distribution)

```powershell
# Build the small launcher exe (7.2 MB) — pairs with dist_exe/
pip install pyinstaller
python build_onefile.py
# → dist\AutoSuStudio.exe + dist_exe\AutoSuStudio.exe
# → double-click AutoSuStudio.exe to start
```

The launcher exe is small (~7 MB) and finds the bundled .venv automatically.
The heavy ML stack (Whisper + torch + transformers) stays in `dist_exe/.venv/`
next to the exe. End-to-end verified on RTX 3050 Ti (4 GB) — see
[docs/TEST_RESULTS_3050TI.md](docs/TEST_RESULTS_3050TI.md).

### Portable folder (no install anywhere)

```bash
python scripts/build_dist_exe.py
# → dist_exe/  (~6.4 GB, includes venv + Whisper + ffmpeg + AutoSuStudio.exe + samples)
```

Then copy `dist_exe/` to any drive (USB, D:, E:) and double-click `AutoSuStudio.exe`.
No Python, no internet, no installation needed. See [docs/DIST_EXE.md](docs/DIST_EXE.md).

### Local GPU variants

| GPU | VRAM | Recommended setup | Verified |
|-----|------|-------------------|----------|
| RTX 3050 Ti (laptop) | 4 GB | `scripts\setup_3050ti.bat` + `.env.3050ti.example` | ✅ [docs/TEST_RESULTS_3050TI.md](docs/TEST_RESULTS_3050TI.md) |
| RTX 3060 / 4060 | 8-12 GB | `pip install` + `.env.example` | — |
| RTX 3080+ / A4000+ | 12+ GB | `.env.example` + `APP_WHISPER_MODEL=pathumma` | — |

## Production deploy

```bash
# On VPS, with MySQL backend
echo "DB_BACKEND=mysql" >> .env
echo "DB_HOST=your-mysql-host" >> .env
echo "DB_USER=autosu" >> .env
echo "DB_PASSWORD=..." >> .env
echo "DB_NAME=autosu" >> .env
echo "MINIMAX_API_KEY=sk-..." >> .env  # for M3 spellfix
echo "TRITON_CACHE_DIR=$(pwd)/data/triton_cache" >> .env
echo "XDG_CACHE_HOME=$(pwd)/data/cache" >> .env
sudo systemctl restart autosu-studio.service
```

## REST API

See the **Developer** page in the UI (after login) for live cURL/Python/JavaScript snippets.

```bash
# Get a token (UI: Developer page → + New Token)
export TOKEN="asu_xxxxx..."

# Upload + queue
UPLOAD_ID=$(curl -s -X POST http://host:55501/api/uploads/init \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"filename":"v.mp4","size":12345678}' | jq -r .upload_id)

curl -X POST "http://host:55501/api/uploads/$UPLOAD_ID/chunk?index=0" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/octet-stream" \
  --data-binary @v.mp4

JOB_ID=$(curl -s -X POST "http://host:55501/api/uploads/$UPLOAD_ID/complete" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"filename":"v.mp4","settings":{"subtitle_template_id":"yellow_pop","model_name":"tiny","language":"th","ai_spellfix_before_burn":true}}' | jq -r .job_id)

# Poll
curl -H "Authorization: Bearer $TOKEN" "http://host:55501/api/jobs/$JOB_ID"
```

## Project structure

```
autosu-studio/
├── main.py                  # FastAPI entry
├── requirements.txt
├── .env.example
├── app/
│   ├── config.py            # pydantic-settings
│   ├── db.py                # dual backend: sqlite + mysql
│   ├── deps.py              # auth dependencies (JWT + asu_xxx tokens)
│   ├── security.py
│   ├── main.py              # app setup
│   ├── core/
│   │   ├── autosu_engine.py # whisper + spellfix + burn (~1700 LoC)
│   │   ├── autosu_settings.py
│   │   ├── ffmpeg.py
│   │   └── ffmpeg_guard.py
│   ├── routers/
│   │   ├── auth.py
│   │   ├── autosu.py        # settings/templates/runtime
│   │   ├── uploads.py
│   │   ├── jobs.py
│   │   ├── api_tokens.py    # personal access tokens
│   │   └── health.py
│   ├── services/
│   │   ├── auth_service.py
│   │   └── job_service.py
│   ├── models/              # pydantic schemas
│   └── workers/
│       └── job_worker.py
├── scripts/
│   └── migrate_sqlite_to_mysql.py
├── static/
│   ├── index.html
│   ├── app.css
│   └── app.js
└── data/                    # runtime (DB, uploads, outputs, cache) — gitignored
```

## Deployment

```bash
# 1. Systemd service
sudo tee /etc/systemd/system/autosu-studio.service > /dev/null <<'EOF'
[Unit]
Description=AutoSu Studio
After=network.target

[Service]
Type=simple
User=sj88
WorkingDirectory=/opt/autosu-studio
EnvironmentFile=/opt/autosu-studio/.env
ExecStart=/opt/autosu-studio/.venv/bin/python main.py
Restart=always
RestartSec=3
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now autosu-studio
```

```bash
# 2. Sync code
rsync -avz --exclude='.venv' --exclude='data' --exclude='__pycache__' \
  /workspace/autosu-studio/ sj88@host:/opt/autosu-studio/
sudo systemctl restart autosu-studio
```

## License

Private — © SJ88
