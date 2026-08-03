#!/usr/bin/env bash
# scripts/install.sh — install AutoSu Studio on a fresh Ubuntu/Debian VPS.
#
# Usage:  sudo bash scripts/install.sh
# Assumes: running as root, fresh system, port 55501 is free, /opt/autosu-studio is empty.
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
    echo "❌ Must run as root (use sudo)" >&2
    exit 1
fi

APP_USER="${APP_USER:-autosu}"
APP_DIR="/opt/autosu-studio"
APP_PORT="${APP_PORT:-55501}"

echo "=================================================="
echo " AutoSu Studio — install on $(hostname)"
echo " APP_USER=$APP_USER  APP_DIR=$APP_DIR  APP_PORT=$APP_PORT"
echo "=================================================="

# ---- 1. System deps ----
echo "▶ Installing system packages (ffmpeg, python3-venv, build tools)…"
apt-get update -qq
apt-get install -y --no-install-recommends \
    python3.11 python3.11-venv python3-pip \
    ffmpeg \
    build-essential libssl-dev libffi-dev \
    sqlite3 \
    curl

# ---- 2. User ----
if ! id "$APP_USER" >/dev/null 2>&1; then
    echo "▶ Creating user $APP_USER…"
    useradd -m -s /bin/bash "$APP_USER"
fi

# ---- 3. App dir ----
if [[ ! -d "$APP_DIR" ]]; then
    echo "▶ Creating $APP_DIR…"
    mkdir -p "$APP_DIR"
fi
chown -R "$APP_USER:$APP_USER" "$APP_DIR"

# ---- 4. Python deps ----
echo "▶ Creating venv + installing Python deps (as $APP_USER)…"
sudo -u "$APP_USER" bash -c "
    cd '$APP_DIR'
    python3 -m venv .venv
    source .venv/bin/activate
    pip install --quiet --upgrade pip
    pip install --quiet -r requirements.txt
    # Heavy: ASR model. Comment out if you don't need it.
    pip install --quiet openai-whisper
"

# ---- 5. .env ----
if [[ ! -f "$APP_DIR/.env" ]]; then
    echo "▶ Seeding .env from .env.example (edit MINIMAX_API_KEY + APP_AUTH_SECRET!)…"
    cp "$APP_DIR/.env.example" "$APP_DIR/.env"
    # Generate a strong secret
    SECRET=$(python3 -c "import secrets; print(secrets.token_urlsafe(48))")
    sed -i "s|APP_AUTH_SECRET=.*|APP_AUTH_SECRET=${SECRET}|" "$APP_DIR/.env"
    chown "$APP_USER:$APP_USER" "$APP_DIR/.env"
    chmod 600 "$APP_DIR/.env"
fi

# ---- 6. Systemd ----
echo "▶ Installing systemd service…"
cp "$APP_DIR/deploy/systemd/autosu-studio.service.example" \
   "/etc/systemd/system/autosu-studio.service"
# User in service file
sed -i "s|^User=.*|User=${APP_USER}|" /etc/systemd/system/autosu-studio.service
sed -i "s|^Group=.*|Group=${APP_USER}|" /etc/systemd/system/autosu-studio.service
systemctl daemon-reload
systemctl enable autosu-studio.service

# ---- 7. Init DB ----
echo "▶ Initialising SQLite DB…"
sudo -u "$APP_USER" bash -c "
    cd '$APP_DIR'
    source .venv/bin/activate
    python scripts/init_db.py
"

# ---- 8. Start ----
echo "▶ Starting autosu-studio.service…"
systemctl restart autosu-studio.service
sleep 2
systemctl --no-pager status autosu-studio.service || true

# ---- 9. Health check ----
echo ""
echo "▶ Health check:"
if curl -s "http://127.0.0.1:${APP_PORT}/healthz"; then
    echo ""
    echo ""
    echo "=================================================="
    echo " ✅ Installed! Open:  http://<server-ip>:${APP_PORT}"
    echo "=================================================="
    echo ""
    echo "Next steps:"
    echo "  1. Edit /opt/autosu-studio/.env and set MINIMAX_API_KEY"
    echo "  2. Create admin:  cd /opt/autosu-studio && source .venv/bin/activate && python scripts/init_db.py --admin admin@yourdomain.com 'StrongPass123!'"
    echo "  3. Restart:  sudo systemctl restart autosu-studio"
    echo "  4. Add nginx + certbot when you have a domain"
else
    echo " ❌ health check failed"
    journalctl -u autosu-studio.service --no-pager -n 30
    exit 1
fi
