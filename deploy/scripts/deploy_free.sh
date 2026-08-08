#!/bin/bash
# ============================================================
# AutoSu Studio FREE — One-shot deploy script
# Target: freesub.cutdee.com (157.85.107.40, RTX 3050 6GB)
# ============================================================
#
# Usage (from sandbox):
#   cd /workspace/autosu-studio
#   bash deploy/scripts/deploy_free.sh
#
# This script:
#   1. Bundles the workspace
#   2. Uploads to FREE server (157.85.107.40)
#   3. Extracts to /opt/autosu-studio/ (overwrites in-place — no versioning on this server)
#   4. Installs Python deps in venv
#   5. Restarts autosu-studio service
#
# Note: FREE server uses in-place deploy (no releases dir).
#       VIP server uses versioned releases for rollback.
# ============================================================

set -e

# --- CONFIG ---
FREE_HOST="157.85.107.40"
FREE_USER="sj88"
FREE_PASS='BsNmc0$TSt$e'
FREE_PORT_API=55501
APP_DIR="/opt/autosu-studio"
LOG_DIR="/opt/autosu-studio/logs"
BUNDLE="/tmp/autosu-free-$(date -u +%Y%m%d_%H%M%S).tgz"

# --- STEP 0: Preflight ---
echo "=== AutoSu Studio FREE Deploy ==="
echo "Target:   freesub.cutdee.com (${FREE_HOST})"
echo "GPU:      RTX 3050 6GB (expected)"
echo ""

# --- STEP 1: Bundle code ---
echo "=== Step 1: Bundle code ==="
cd /workspace/autosu-studio
find . -name __pycache__ -type d -exec rm -rf {} + 2>/dev/null
tar czf "$BUNDLE" \
  --exclude='.venv' \
  --exclude='.git' \
  --exclude='data' \
  --exclude='__pycache__' \
  --exclude='*.pyc' \
  --exclude='.env' \
  app/ static/ main.py env.prod.example requirements.txt \
  docs/ DEPLOYMENT_DUAL.md README.md
ls -la "$BUNDLE"
echo ""

# --- STEP 2: Upload via paramiko ---
echo "=== Step 2: Upload to FREE server ==="
/usr/bin/python3.11 <<PYEOF
import paramiko, time

FREE_HOST = "${FREE_HOST}"
FREE_USER = "${FREE_USER}"
FREE_PASS = "${FREE_PASS}"
BUNDLE = "${BUNDLE}"
APP_DIR = "${APP_DIR}"
LOG_DIR = "${LOG_DIR}"
API_PORT = ${FREE_PORT_API}

def run_sudo(ssh, cmd, timeout=120):
    chan = ssh.get_transport().open_session()
    chan.settimeout(timeout)
    chan.exec_command('sudo -S ' + cmd)
    time.sleep(0.5)
    chan.sendall((FREE_PASS + '\n').encode())
    chan.shutdown_write()
    out = b''
    while True:
        try:
            data = chan.recv(8192)
            if not data: break
            out += data
        except:
            break
    return out.decode()

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect(FREE_HOST, username=FREE_USER, password=FREE_PASS, timeout=15, banner_timeout=30, auth_timeout=30)
print(f'Connected to {FREE_HOST}')

bundle_name = BUNDLE.split('/')[-1]
sftp = ssh.open_sftp()
sftp.put(BUNDLE, '/tmp/' + bundle_name)
sftp.close()
print(f'Uploaded: /tmp/' + bundle_name)

# Backup current (just rename)
print('Backup current...')
print(run_sudo(ssh, f'cp -a {APP_DIR}/app {APP_DIR}/app.bak.$(date -u +%Y%m%d_%H%M%S) 2>&1 | tail -3'))

# Extract in place
print('Extract...')
print(run_sudo(ssh, f'cd {APP_DIR} && tar xzf /tmp/' + bundle_name))

# Install deps (idempotent)
print('Install deps (idempotent)...')
print(run_sudo(ssh, f'{APP_DIR}/.venv/bin/pip install --no-cache-dir -r {APP_DIR}/requirements.txt 2>&1 | tail -3', timeout=180))

# Restart
print('Restart...')
print(run_sudo(ssh, 'systemctl restart autosu-studio'))
time.sleep(8)

# Health check
print('Health check...')
print(run_sudo(ssh, f'curl -s http://127.0.0.1:{API_PORT}/healthz'))
print(run_sudo(ssh, f'curl -sk https://freesub.cutdee.com/healthz'))

print('\n=== FREE DEPLOY COMPLETE ===')
print(f'Domain: https://freesub.cutdee.com')
print(f'API: http://127.0.0.1:{API_PORT}')
print(f'Logs: {LOG_DIR}/')
ssh.close()
PYEOF

echo ""
echo "=== Done ==="
