# AutoSu Studio

> Upload video → Pick a style → Get back a video with burned-in subtitles. Powered by Whisper + Pathumma (Thai-specialized) + ffmpeg + M3 AI spellfix.

**🌐 Live**: [https://<prod-domain>](https://<prod-domain>) · [📚 Manual](https://<prod-domain>/manual/) · [📋 Project Proposal](https://<prod-domain>/proposal/)
**🛠️ Dev**: [https://<dev-domain>](https://<dev-domain>)

> **🔐 SECURITY:** This README contains server credentials for handoff. The repo is **PRIVATE** on GitHub. Never make it public without rotating all credentials first. See [SECURITY.md](./SECURITY.md) for credential handling best practices.

---

## 🚀 Quick Start (3 minutes)

```bash
# 1. Open the site
https://<prod-domain>

# 2. Click "🚀 ใช้งานแบบแขก" (no signup needed)

# 3. Click "📤 งานใหม่" → drag MP4 file

# 4. Wizard (default settings work for Thai):
#    - Language: th
#    - Model: 🇹🇭 Pathumma (recommended for Thai)
#    - Template: yellow_pop (TikTok style)
#    - Max words/line: 4

# 5. Click "🚀 เริ่มงานซับ" → wait 30-90s

# 6. Download MP4 + SRT + ASS
```

---

## 📋 Table of Contents

1. [What is AutoSu Studio?](#what-is-autosu-studio)
2. [Tech Stack](#tech-stack)
3. [Server Access](#server-access) ← start here for handoff
4. [Local Development Setup](#local-development-setup)
5. [Production Deployment](#production-deployment)
6. [Project Structure](#project-structure)
7. [API Reference](#api-reference)
8. [Configuration](#configuration)
9. [Operations](#operations)
10. [Troubleshooting](#troubleshooting)
11. [Roadmap](#roadmap)
12. [Security](#security)
13. [License](#license)

## 📚 Documentation Index

| Document | Purpose | Audience |
|---|---|---|
| **[README.md](README.md)** | Quick start + handoff | Everyone |
| **[ARCHITECTURE.md](ARCHITECTURE.md)** | System architecture, data flow, layers | Developers, architects |
| **[DATABASE.md](DATABASE.md)** | Schema, ER diagram, queries, migrations | Developers, DBAs |
| **[RUNBOOK.md](RUNBOOK.md)** | Day-to-day operations | SRE, ops |
| **[TROUBLESHOOTING.md](TROUBLESHOOTING.md)** | Issue cookbook (symptom → fix) | Everyone |
| **[CHANGELOG.md](CHANGELOG.md)** | User-facing version history | End users, integrators |
| **[GLOSSARY.md](GLOSSARY.md)** | Terms and acronyms | Newcomers |
| **[CONTRIBUTING.md](CONTRIBUTING.md)** | Code style, PR process | Developers |
| **[SECURITY.md](SECURITY.md)** | Secrets handling policy | Everyone |
| **[PLAN.md](PLAN.md)** | Internal roadmap | Maintainers |
| **[docs/RECIPES/](docs/RECIPES/)** | How-to guides (add model, template, language, router) | Developers |
| **[deploy/manual/](deploy/manual/index.html)** | User manual (TH/EN, 20 sections) | End users |
| **[deploy/proposal/](deploy/proposal/index.html)** | Project proposal (TH/EN, 22 sections) | Stakeholders |

---

## What is AutoSu Studio?

AutoSu Studio is a web app that does **automatic subtitle generation + burning** for videos, with **Thai-specialized support**. Two systems in one:

1. **Membership** — auth, JWT tokens, API tokens, dashboard
2. **Subtitle** — ASR (6 models), 21 templates, AI spellfix, real-time progress

### Key Features

- 🇹🇭 **Pathumma Thai ASR** — Thai-specialized Whisper via `biodatlab/whisper-th-medium-combined` (0.76 B params, ~1.6 GB on disk, ~1.5 GB VRAM at fp16) — auto-selected when `language=th`
- 🎬 **21 templates** — TikTok, YouTube, Gaming, Luxury, Karaoke
- 🧠 **M3 AI Spellfix** — fixes ASR typos (names, technical terms)
- 🚀 **3-minute workflow** — guest mode, drag-drop, real-time progress
- 📱 **Mobile responsive** — works on iOS/Android browsers
- 🔌 **Full API** — 45 endpoints, WebSocket, Python/JS snippets
- 🌓 **Dark/Light theme** + **i18n TH/EN**

### Live URLs

| URL | Use |
|---|---|
| https://<prod-domain> | Production (<prod-domain>, port 55501) |
| https://<prod-domain>/manual/ | User manual (20 sections, 18 screenshots) |
| https://<prod-domain>/proposal/ | Project proposal (22 sections) |
| https://<dev-domain> | Dev (parallel deployment) |
| https://github.com/lnwsj/autosu-studio | GitHub (private) |

---

## Tech Stack

### Backend
- **Python 3.14** (dev box `sj88ai`) / **Python 3.12** (prod) + **FastAPI 0.141** + **Uvicorn 0.52** (ASGI)
- **Pydantic v2.13** for data validation
- **PyMySQL** for MySQL 8 connection (prod); **SQLite** default (dev)
- **faster-whisper** (CTranslate2) — `tiny` / `base` / `small` / `medium` / `large` / `large-v3` (default `medium` since v1.5.0)
- **biodatlab/whisper-th-medium-combined** (Pathumma-class Thai-specialized Whisper, 0.76 B params, ~1.6 GB on disk) — auto-selected for `language=th` since v1.5.0
- **HF transformers 5.14** + **torch 2.13** for Pathumma — install via `scripts/deploy_tier3_install.py`
- **ffmpeg 8.0** (dev) / 6.1 (prod) for burn (NVENC `preset p1` since v1.5.0 = ~12x faster than `p4`)
- **pythainlp 5.3** for Thai tokenization (newmm engine)
- **soundfile / librosa / sentencepiece** for Pathumma audio decoding
- **httpx 0.28** for M3 API client

### Frontend
- **Vanilla JS** (no build step)
- **HTML5 + CSS3**
- **WebSocket** for live progress
- **localStorage** for token + prefs

### Infrastructure
- **Ubuntu 24.04 LTS** (prod) · **Ubuntu 26.04 LTS** (dev box `sj88ai`)
- **systemd** (autosu-studio.service, autosu-studio-dev.service)
- **nginx 1.24** (reverse proxy + SSL — prod only)
- **Let's Encrypt** (auto-renew)
- **Cloudflare** (DNS + DDoS protection)

### Performance (v1.5.0)

End-to-end job time on the dev box (`sj88ai`, RTX 2050 4 GB) for the
23.6 s Thai workshop video (`VID_20260519_175048_lens22mm_right.mp4`,
1080×1920, ~46 MB, default settings — `language=th`, `model_name=medium`,
`Pathumma` auto-selected):

| Stage | Time | Speedup vs baseline | Speedup vs prev tier |
|---|---|---|---|
| **v1.4.2 baseline** (large-v3 + p4) | **48.0 s** | 1.00x | — |
| **v1.5.0 Tier 1** (medium + p1 + prewarm) | 25.4 s | **1.89x** | 1.89x |
| **v1.5.0 Tier 2** (adaptive + pre-extract audio) | 24.92 s | **1.93x** | 1.02x |
| **v1.5.0 Tier 3** (Pathumma + CUDNN fallback) | 10.46 s | **4.59x** | 2.38x |
| **v1.5.0 Tier 3+** (VRAM free opt-out + ASR opts) | **10.16 s** | **4.73x** | 1.03x |

Reproduce with `scripts/tier3_bench.py`.  Per-stage breakdown is in
`CHANGELOG.md` (v1.5.0).

Key wins:
- **ASR**: large-v3 (37 s) → `medium` (Tier 1) → Pathumma Thai-specialized
  (Tier 3) → **~5 s** (7.4x ASR speedup)
- **Burn**: `p4` (2.8 s) → `p1` (1.7 s) (Tier 1) → **1.65x burn speedup**
- **Model load**: 5-6 s cold → 0 s (prewarmed at worker startup, Tier 1)
- **Pathumma auto-selection** for `language=th` removes 30+ s of slower
  faster-whisper large-v3 inference on real Thai content
- **Pre-extract audio** to 16 kHz mono WAV so ASR + burn share the
  same compact audio (Tier 2)

### Hardware

| Role | Hostname | CPU | RAM | Disk | GPU | OS | Notes |
|---|---|---|---|---|---|---|---|
| **Prod** | (<prod-domain>) | 32 cores | 15 GB | 193 GB | RTX 3050 6GB | Ubuntu 24.04.4 | Public, HTTPS via Cloudflare |
| **Dev** | `sj88ai` (192.168.1.42) | AMD Ryzen 5 7535HS · 12 cores | 6.6 GB | 462 GB | RTX 2050 4GB | Ubuntu 26.04 | LAN-only, multi-instance (prod + dev ports) |

Network: 1 Gbps LAN + public IPv6 on dev box.

---

## Server Access

> **🔐 Full credentials are in `SERVER.md` (gitignored)**
> This section shows the structure. To get real values, contact the original owner.

### Server Inventory (with credentials)

> **🔐 GitHub repo is PRIVATE.** Only invited collaborators can see this. If you fork or make the repo public, **rotate all credentials immediately**.

#### 🖥️ Production Server (<prod-domain>)

| Field | Value |
|---|---|
| **Public IP** | `<vps-host>` |
| **Domain** | `<prod-domain>` |
| **OS** | Ubuntu 24.04.4 LTS |
| **SSH User** | `sj88` |
| **SSH Password** | `BsNmc0$TSt$e` |
| **Sudo** | NOPASSWD (in /etc/sudoers.d/sj88) |
| **Backend port** | `55501` (FastAPI) |
| **HTTPS** | `443` (nginx + Let's Encrypt) |
| **HTTP** | `80` (redirects to HTTPS) |
| **Code path** | `/opt/autosu-studio/` |
| **Python venv** | `/opt/autosu-studio/.venv/` |
| **Data dir** | `/opt/autosu-studio/data/` |
| **Model dir** | `/opt/autosu-studio/models/` |
| **Service** | `autosu-studio.service` (systemd) |
| **Static sites** | `/var/www/manual/` · `/var/www/proposal/` |

#### 🧪 Dev Box (`sj88ai` — local workstation, multi-instance)

| Field | Value |
|---|---|
| **LAN IP** | `192.168.1.42` |
| **Hostname** | `sj88ai` |
| **Public IPv6** | `2001:fb1:168:9b90:ce28:aaff:fec9:b16a` (outbound only) |
| **OS** | Ubuntu 26.04 LTS ("Resolute Raccoon") |
| **Kernel** | `7.0.0-29-generic` |
| **CPU** | AMD Ryzen 5 7535HS · 12 cores |
| **RAM** | 6.6 GB · 4 GB swap |
| **Disk** | 462 GB (LVM) · 429 GB free |
| **GPU** | NVIDIA GeForce RTX 2050 (4 GB) · driver 580.173.02 |
| **iGPU** | AMD Radeon 680M (Rembrandt) |
| **Tailscale** | installed (outbound) |
| **Domains** | `<dev-domain>` (prod port via Tailscale/proxy) |
| **Backend ports** | `55501` (prod instance) + `44441` (dev instance) — both run as systemd services |
| **Code paths** | `/opt/autosu-studio/` + `/opt/autosu-studio-dev/` |
| **Services** | `autosu-studio.service` (prod) + `autosu-studio-dev.service` (dev) |
| **SSH user** | `sj88` · NOPASSWD sudo (`/etc/sudoers.d/sj88`) |
| **SSH key** | `~/.ssh/id_ed25519_autosu.pub` pushed (no password login needed) |
| **DB** | SQLite per instance (no MySQL client installed) |
| **Install date** | 2026-08-07 |
| **Use** | Test new features on dev port (44441) before promoting to prod port (55501); both share the same `sj88ai` hostname |

#### 🗄️ MySQL Host (shared with other services)

| Field | Value |
|---|---|
| **Host** | `<mysql-host>` |
| **Port** | `3306` |
| **Root user** | `root` |
| **Root password** | `SJja0238@@2026` |
| **App user** | `autosu` |
| **App password** | `A_su_WD4eJY9suw0Q6RJEspkk1qMd0u4` |
| **Databases** | `autosu` (prod) · `autosu_dev` (dev) · `subcut` (other) |

#### 🤖 M3 AI API (Spellfix + Template Suggestions)

| Field | Value |
|---|---|
| **Base URL** | `https://api.minimax.io` |
| **API Key** | `sk-cp-...` (see env var `MINIMAX_API_KEY` on server) |
| **Model** | `MiniMax-M3` |
| **API Style** | `openai` (OpenAI-compatible) |

> Get the M3 API key from the server: `ssh sj88@<vps-host> 'grep MINIMAX_API_KEY /opt/autosu-studio/.env'`

#### 🐙 GitHub

| Field | Value |
|---|---|
| **Repo** | `https://github.com/lnwsj/autosu-studio` |
| **Visibility** | **Private** (do NOT change to public) |
| **PAT env var** | `GITHUB_PAT_LNWSJ` (for push automation) |

### SSH Access

```bash
# Password (current)
ssh sj88@<vps-host>

# Add your SSH key (recommended)
ssh-copy-id -i ~/.ssh/id_ed25519.pub sj88@<vps-host>
```

**To get the password**, see `SERVER.md` (ask owner if you don't have access).

### Common Tasks

```bash
# SSH into dev box (uses key, no password prompt)
ssh -i ~/.ssh/id_ed25519_autosu sj88@192.168.1.42

# Restart both services
sudo systemctl restart autosu-studio.service autosu-studio-dev.service

# Check status (both)
systemctl status autosu-studio.service --no-pager -n 5
systemctl status autosu-studio-dev.service --no-pager -n 5

# View logs
journalctl -u autosu-studio.service -n 100 --no-pager
journalctl -u autosu-studio-dev.service -n 100 --no-pager

# Health check (LAN)
curl http://192.168.1.42:55501/healthz    # prod instance
curl http://192.168.1.42:44441/healthz    # dev instance
# Or externally
curl https://<prod-domain>/healthz

# Disk + VRAM
df -h /opt
nvidia-smi --query-gpu=driver_version,name,memory.total,memory.free --format=csv

# Deploy new code (dev first, then prod)
cd /opt/autosu-studio-dev
git pull origin main
.venv/bin/pip install -r requirements.txt
sudo systemctl restart autosu-studio-dev.service
curl http://127.0.0.1:44441/healthz   # smoke test
# If green:
cd /opt/autosu-studio
git pull origin main
.venv/bin/pip install -r requirements.txt
sudo systemctl restart autosu-studio.service
```

---

## Local Development Setup

### Prerequisites
- Python 3.12+
- NVIDIA GPU with 6GB+ VRAM (or use `small`/`tiny` models on CPU)
- ffmpeg + ffprobe
- Git

### Clone + Install

```bash
git clone https://github.com/lnwsj/autosu-studio.git
cd autosu-studio
python -m venv .venv
.venv/bin/pip install -r requirements.txt
```

### Configure

```bash
cp env.prod.example .env
# Edit .env — minimum needed:
#   APP_AUTH_SECRET=<generate with: python -c "import secrets; print(secrets.token_urlsafe(64))">
#   DB_BACKEND=sqlite  (for local dev)
#   MINIMAX_API_KEY=<your M3 key>
```

### Run

```bash
.venv/bin/python main.py
# → http://localhost:55501
```

### Code Style
- Python: PEP 8, type hints
- JavaScript: ES6+, no build step
- Lines: < 200 per file preferred
- Tests: pytest (when added)

---

## Production Deployment

### Architecture

```
┌────────────────────────────────────────┐
│  Browser (vanilla JS)                  │
│  index.html + app.js + i18n.js         │
└─────────────┬──────────────────────────┘
              │ HTTPS
              ▼
┌────────────────────────────────────────┐
│  nginx (Let's Encrypt SSL)             │
│  ├─ /manual/   → /var/www/manual/      │
│  ├─ /proposal/ → /var/www/proposal/    │
│  └─ /          → proxy → 127.0.0.1:55501
└─────────────┬──────────────────────────┘
              │ HTTP
              ▼
┌────────────────────────────────────────┐
│  FastAPI (uvicorn)                     │
│  - 12 routers (45 endpoints)           │
│  - Static frontend at /static/         │
│  - Background worker (1 concurrent)    │
└─────────────┬──────────────────────────┘
              │
              ▼
┌─────────────────────┐    ┌──────────────┐
│ MySQL 8             │    │ GPU RTX 3050 │
│ <mysql-host>:3306    │    │ Pathumma     │
│ db=autosu           │    │ 2.3 GB       │
└─────────────────────┘    └──────────────┘
```

### Step 1: System Prep

```bash
# Install system deps
sudo apt update
sudo apt install -y python3.12 python3.12-venv ffmpeg git

# NVIDIA driver + CUDA (if not installed)
sudo apt install -y nvidia-driver-560 nvidia-cuda-toolkit
sudo reboot
```

### Step 2: Deploy Code

```bash
sudo mkdir -p /opt/autosu-studio
sudo chown sj88:sj88 /opt/autosu-studio
cd /opt/autosu-studio
git clone https://github.com/lnwsj/autosu-studio.git .

# Create venv
python -m venv .venv
.venv/bin/pip install -r requirements.txt
```

### Step 3: Configure `.env`

```bash
cp env.prod.example .env
chmod 600 .env
# Fill in real values — see SERVER.md for sources
nano .env
```

### Step 4: systemd Service

```bash
sudo cp deploy/systemd/autosu-studio.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now autosu-studio.service
sudo systemctl status autosu-studio.service
```

### Step 5: nginx

```bash
sudo cp deploy/nginx/<prod-domain>.conf /etc/nginx/sites-enabled/
sudo cp deploy/nginx/<prod-domain>.ssl.conf /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl restart nginx
```

### Step 6: SSL

```bash
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d <prod-domain>
# Auto-renews via cron
```

### Step 7: Verify

```bash
curl https://<prod-domain>/healthz
# Should return: {"ok":true,"version":"0.1.0","db_ok":true}
```

---

## Project Structure

```
autosu-studio/
├── main.py                  # FastAPI entry (delegates to app.main:app)
├── requirements.txt
├── env.prod.example         # Sanitized .env template
├── .gitignore
│
├── app/                     # Backend
│   ├── main.py              # FastAPI app + lifespan + middleware
│   ├── config.py            # pydantic-settings
│   ├── db.py                # MySQL/SQLite adapter (placeholder translation)
│   ├── deps.py              # FastAPI dependencies (auth)
│   ├── realtime.py          # WebSocket pub-sub
│   ├── models/              # Pydantic schemas
│   ├── routers/             # 12 routers, 45 endpoints
│   │   ├── auth.py
│   │   ├── uploads.py
│   │   ├── jobs.py
│   │   ├── autosu.py
│   │   ├── preflight.py
│   │   ├── normalize.py
│   │   ├── preview.py
│   │   ├── dashboard.py
│   │   ├── gallery.py
│   │   ├── api_tokens.py
│   │   ├── health.py
│   │   └── ws.py            # WebSocket
│   ├── services/            # auth_service, job_service
│   ├── core/                # engine + ffmpeg + settings
│   │   ├── autosu_engine.py
│   │   ├── ffmpeg.py
│   │   ├── ffmpeg_guard.py
│   │   └── autosu_settings.py
│   └── workers/
│       └── job_worker.py    # Background worker thread
│
├── static/                  # Frontend (vanilla JS)
│   ├── index.html
│   ├── app.js
│   ├── app.css
│   ├── i18n.js
│   └── assets/templates/    # 21 preview MP4s (cached)
│
├── deploy/                  # Server configs (safe to commit)
│   ├── systemd/             # 3 service files
│   ├── nginx/               # 2 nginx configs
│   ├── cron/                # 1 cron file
│   ├── manual/              # User manual (75KB + 29 PNGs)
│   └── proposal/            # Project proposal (84KB + 16 PNGs)
│
├── data/                    # Runtime (gitignored)
│   ├── uploads/{user}/{job}/
│   ├── outputs/{user}/{job}/withsub/
│   └── cache/
│
├── models/                  # Model weights (gitignored, 5+ GB)
│   ├── whisper/
│   └── pathumma/            # 2.9 GB safetensors
│
├── SERVER.md                # 🔐 Server credentials (gitignored)
├── SECURITY.md              # 🔒 Security best practices
├── PLAN.md                  # Roadmap + sprint history
└── README.md                # ← you are here
```

---

## API Reference

Full reference: see [deploy/manual/index.html](https://<prod-domain>/manual/) (Section 15) or the Developer page in the UI.

### Quick Reference

| Method | Path | Use |
|---|---|---|
| POST | /api/auth/guest | Create guest session |
| POST | /api/auth/login | Email login |
| POST | /api/auth/register | Signup |
| GET | /api/auth/me | Profile |
| POST | /api/uploads/init | Start chunked upload |
| POST | /api/uploads/{id}/chunk | Upload chunk (5 MB) |
| POST | /api/uploads/{id}/complete | Finish + create job |
| GET | /api/jobs | List jobs (filter, search, sort) |
| GET | /api/jobs/{id} | Job detail + status |
| DELETE | /api/jobs/{id} | Cancel running / delete |
| GET | /api/jobs/{id}/cues | Get subtitle cues |
| PUT | /api/jobs/{id}/cues | Edit cues + re-burn |
| GET | /api/jobs/{id}/events | Log events (polling) |
| GET | /api/jobs/{id}/events/stream | SSE log stream |
| GET | /api/jobs/{id}/download | Download all artifacts |
| GET | /api/jobs/{id}/output/{name} | Download specific file |
| POST | /api/jobs/{id}/rerun | Re-run with same settings |
| POST | /api/jobs/{id}/reburn | Re-burn from existing SRT |
| GET | /api/jobs/{id}/export.srt | Export SRT |
| GET | /api/jobs/{id}/export.vtt | Export VTT |
| GET | /api/autosu/templates | List 21 templates |
| POST | /api/autosu/suggest-templates | AI template suggestion (M3) |
| GET | /api/autosu/runtime | Server runtime info |
| GET | /api/autosu/settings | User settings |
| PUT | /api/autosu/settings | Update settings |
| GET | /api/preflight | Preflight config |
| POST | /api/preflight/warn | VRAM/time warning |
| GET | /api/gallery/recent | Public gallery |
| GET | /api/gallery/jobs/{id} | Public job detail |
| GET | /api/dashboard/stats | User stats |
| GET | /api/dashboard/recent | Recent jobs |
| GET/POST/DELETE | /api/me/tokens | Personal access tokens |
| GET | /api/stats | Public stats |
| GET | /healthz | Health check (no /api prefix!) |
| GET | /version | Version info |
| WS | /ws/jobs/{id} | WebSocket live updates |

### Python Example — Full Pipeline

```python
import requests
import time

API = "https://<prod-domain>"
TOKEN = "pat_xxxxx"  # from Developer page
H = {"Authorization": f"Bearer {TOKEN}"}

# 1. Upload (chunked)
with open("video.mp4", "rb") as f:
    init = requests.post(f"{API}/api/uploads/init",
        json={"filename": "video.mp4", "size": 12345}, headers=H).json()
    upload_id = init["upload_id"]
    idx = 0
    while True:
        chunk = f.read(5 * 1024 * 1024)
        if not chunk: break
        requests.post(f"{API}/api/uploads/{upload_id}/chunk",
            params={"index": idx}, data=chunk,
            headers={**H, "Content-Type": "application/octet-stream"})
        idx += 1

# 2. Create job
job = requests.post(f"{API}/api/uploads/{upload_id}/complete",
    json={"filename": "video.mp4", "settings": {
        "model_name": "pathumma",         # Thai-specialized
        "language": "th",
        "subtitle_template_id": "yellow_pop",
        "max_words_per_line": 4,
        "ai_spellfix_before_burn": True,
    }}, headers=H).json()
job_id = job["job_id"]

# 3. Wait for done
while True:
    d = requests.get(f"{API}/api/jobs/{job_id}", headers=H).json()
    if d["status"] in ("done", "error"):
        break
    print(f"  {d['status']}: {d.get('progress_pct', 0)}%")
    time.sleep(3)

# 4. Download
if d["status"] == "done":
    mp4 = requests.get(f"{API}/api/jobs/{job_id}/download", headers=H)
    with open("output.mp4", "wb") as f:
        f.write(mp4.content)
    print(f"✅ Saved: output.mp4 ({len(mp4.content)} bytes)")
```

---

## Configuration

All config is via environment variables. See `env.prod.example` for the full list.

### Key Variables

| Variable | Default | Description |
|---|---|---|
| `APP_HOST` | 0.0.0.0 | Bind address |
| `APP_PORT` | 55501 | Bind port |
| `APP_LOG_LEVEL` | INFO | Log level |
| `APP_AUTH_SECRET` | (random) | **CHANGE IN PROD** — JWT signing key |
| `APP_AUTH_ACCESS_TTL_SEC` | 900 | Access token TTL (15 min) |
| `APP_AUTH_REFRESH_TTL_SEC` | 2592000 | Refresh token TTL (30 days) |
| `DB_BACKEND` | sqlite | sqlite or mysql |
| `DB_HOST` | localhost | MySQL host |
| `DB_USER` | autosu | MySQL user |
| `DB_PASSWORD` | (none) | MySQL password |
| `DB_NAME` | autosu | MySQL database |
| `APP_WHISPER_CACHE_MAX_MODELS` | 2 | Whisper models to keep in memory |
| `APP_WHISPER_UNLOAD_AFTER_RUN` | 1 | Unload after each job (saves VRAM) |
| `APP_FFMPEG_GLOBAL_MAX` | 3 | Max concurrent ffmpeg processes |
| `APP_SUBTITLE_PIPELINE_ENABLED` | true | Set false to disable subtitle jobs |
| `MINIMAX_API_KEY` | (none) | M3 API key |
| `MINIMAX_BASE_URL` | https://api.minimax.io | M3 API base |
| `MINIMAX_MODEL` | MiniMax-M3 | M3 model name |
| `MINIMAX_API_STYLE` | openai | openai or anthropic |
| `AUTOSU_MINIMAX_BATCH_SIZE` | 40 | Cues per spellfix request |
| `AUTOSU_MINIMAX_TIMEOUT_SEC` | 60 | Spellfix timeout |
| `AUTOSU_PATHUMMA_MODELS_DIR` | /opt/autosu-studio/models/pathumma | Pathumma model path |
| `AUTOSU_PATHUMMA_DEVICE` | cuda | cuda or cpu |
| `TRITON_CACHE_DIR` | (none) | Triton cache for Whisper |
| `XDG_CACHE_HOME` | (none) | HF cache |

---

## Operations

### Daily Checks
```bash
# 1. Service up
systemctl is-active autosu-studio.service
systemctl status autosu-studio.service --no-pager

# 2. Health endpoint
curl https://<prod-domain>/healthz | jq

# 3. VRAM usage
nvidia-smi --query-gpu=memory.used,memory.free --format=csv

# 4. Disk
df -h /opt /var

# 5. Recent errors
journalctl -u autosu-studio.service -n 100 --no-pager | grep -i error
```

### Monitoring Cron (5 min)
```bash
# /etc/cron.d/autosu-monitor (auto-installed)
*/5 * * * * /usr/local/bin/autosu-monitor.sh
```

This script checks:
- Service active
- HTTPS reachable
- Health endpoint OK
- VRAM < 90%
- Disk < 80%

### Backup
Currently manual. See `SERVER.md` for backup procedure.
**TODO (Sprint 5):** automate daily backup to S3/Backblaze.

### Scaling
- **Concurrent jobs:** default 1. Increase `APP_WORKER_MAX_CONCURRENCY` if multi-GPU.
- **VRAM:** Pathumma fits 6GB. Large needs 10GB. If adding large, upgrade GPU.
- **Storage:** outputs accumulate. Cron cleanup (delete > 30 days).

---

## Troubleshooting

### Common Issues

| Issue | Solution |
|---|---|
| `401 Unauthorized` | Token expired — log in again |
| `CUDA out of memory` | Use smaller model (`small`/`tiny`) or wait for current job to finish |
| `ffmpeg convert failed` | File may be corrupted — re-upload |
| `spellfix parse failed` | M3 API rate-limited — retries automatically |
| `503 Service Unavailable` | Service restarting — wait 5 seconds, retry |
| `404 on /api/healthz` | Use `/healthz` (no /api prefix!) |
| Burn timeout | Video too long — use `small` model + lower resolution |

### Debug Mode

```bash
# On server
journalctl -u autosu-studio.service -f

# Local
APP_LOG_LEVEL=DEBUG .venv/bin/python main.py
```

### Recent Fixes (Sprint 4)
- Pathumma integration with HF transformers
- Cue grouping (max_words_per_line)
- pythainlp newmm tokenization
- `_extract_cues_pathumma` return value fix (was returning language as error)

---

## Roadmap

### Sprint 5 (Q3 2026)
- PWA (install as mobile app)
- Email notifications
- Webhooks (Slack/Discord/Line)
- TTML/STL export

### Sprint 6 (Q4 2026)
- Cue editor v2 (waveform + seek)
- Rate limiting
- Prometheus metrics
- Audit log

### Sprint 7 (2027)
- Custom template builder
- Speaker diarization
- Background music separation
- Pro tier ($5/mo)

See `PLAN.md` for full roadmap.

---

## Security

🔒 **Read `SECURITY.md` before deploying.** It covers:
- Why plaintext credentials in git are dangerous
- This repo's secret inventory
- SSH key setup
- Pre-commit hooks for secret detection
- Breach response procedure

🔐 **Real credentials are in `SERVER.md` (gitignored).** Distribute only via secure channel.

---

## Changelog

| Date | Version | Changes |
|---|---|---|
| 2026-08-01 | 1.0.0 | Initial release (rebuilt from tt2026online-v3) |
| 2026-08-02 | 1.1.0 | Sprint 1: WebSocket + multi-file + Gallery + i18n |
| 2026-08-03 | 1.2.0 | Sprint 2: Template preview + Compare + Preflight |
| 2026-08-04 | 1.3.0 | Sprint 3: 7-step Wizard + AI picker + M3 spellfix |
| 2026-08-05 | 1.4.0 | Sprint 4: Pathumma Thai ASR + cue grouping |
| 2026-08-05 | 1.4.2 | User manual + Project proposal + SECURITY.md |

---

## License

Private — © SJ88. All rights reserved.

This project is for internal use only. No public license granted.

---

## Contributing

1. Read `SECURITY.md` first
2. Create a feature branch: `git checkout -b feature/your-feature`
3. Make changes + test locally
4. Push: `git push origin feature/your-feature`
5. Open PR on GitHub
6. Wait for review

Code style:
- Python: PEP 8, type hints
- JavaScript: ES6+
- Comments: English (technical) or Thai (UI strings via i18n)

---

## Support

- **Documentation:** https://<prod-domain>/manual/
- **Project proposal:** https://<prod-domain>/proposal/
- **GitHub issues:** (private repo — contact owner)
- **Logs:** `journalctl -u autosu-studio.service`

---

**Maintained by:** Mavis (Mavis Agent) + SJ88
**Last updated:** 2026-08-05
