# AutoSu Studio

> Upload video → Pick a style → Get back a video with burned-in subtitles. Powered by Whisper + ffmpeg + M3 AI spellfix.

**Live**: [157.85.107.40:55501](http://157.85.107.40:55501) (deployed on VPS)

## Features

- 🎬 **21 subtitle templates** — default, outline, yellow_pop, neon, blue_glow, box, sticker, green_pop, karaoke, luxury_gold, comic_burst, red_alert, purple_punch, cyan_ice, orange_sale, white_shadow, black_label, retro_pixel, soft_pastel, lime_pop, random_mix
- 🤖 **5 Whisper models** — tiny, base, small, medium, large-v3
- 🇹🇭 **Thai syllable chunking** — pythainlp syllable_tokenize (with newmm + char-split fallbacks)
- 🧠 **M3 AI spellfix** — MiniMax-M3 via OpenAI-compat endpoint (auto-think-strip + unclosed-think handling)
- 🔧 **Encoder chain fallback** — libx264 → h264_nvenc → other
- 💾 **Dual DB backend** — SQLite (dev) + MySQL (prod) via pymysql + dbutils.PooledDB
- 🔌 **REST API + Personal Access Tokens** — `Authorization: Bearer asu_xxx` for scripts/CI
- 🌓 **Dark/Light theme**
- 📱 **Mobile responsive**
- 🔐 **JWT auth + cookie session**

## Stack

- **Backend**: FastAPI + uvicorn
- **DB**: MySQL 8 (production) or SQLite (dev)
- **ASR**: faster-whisper (CTranslate2) + Whisper (CUDA, fp16 with autocast — see [docs/reports/gpu_medium_fp16_20260830.md](docs/reports/gpu_medium_fp16_20260830.md) for the 4 GB card workaround)
- **AI**: MiniMax M3 (OpenAI-compat)
- **Burn**: ffmpeg (libx264 + h264_nvenc chain)
- **Frontend**: vanilla HTML/CSS/JS (no build step)

## Quick start

```bash
# Local dev (SQLite)
python -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env  # then edit
.venv/bin/python main.py
# → http://localhost:55501
```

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
