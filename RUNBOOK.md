# 📘 AutoSu Studio — Operations Runbook

> **Audience:** SRE, ops, anyone who needs to keep the system running.
> **Last updated:** 2026-08-07
> **Servers:**
>   - **Prod** `<vps-host>` (`freesub.cutdee.com`) — sj88, sudo NOPASSWD
>   - **Dev box** `192.168.1.42` (`sj88ai`) — sj88, sudo NOPASSWD, key-based auth (no password prompt)
>     runs BOTH `autosu-studio.service` (port 55501) and `autosu-studio-dev.service` (port 44441)

---

## 📋 Table of Contents

1. [Quick Reference](#quick-reference)
2. [Daily Checks](#daily-checks)
3. [Service Management](#service-management)
4. [Log Inspection](#log-inspection)
5. [Database Operations](#database-operations)
6. [File System Operations](#file-system-operations)
7. [GPU / VRAM Management](#gpu--vram-management)
8. [Deploy Code Changes](#deploy-code-changes)
9. [Monitoring Setup](#monitoring-setup)
10. [Scaling Operations](#scaling-operations)
11. [Emergency Procedures](#emergency-procedures)
12. [Routine Maintenance](#routine-maintenance)

---

## Quick Reference

### Server Access

```bash
# Dev box (sj88ai, 192.168.1.42) — key-based, no password prompt
ssh -i ~/.ssh/id_ed25519_autosu sj88@192.168.1.42
# After `ssh-add ~/.ssh/id_ed25519_autosu` once: just `ssh sj88@192.168.1.42`

# Prod (freesub.cutdee.com) — password or key
ssh sj88@<vps-host>

# Sudo
sudo -n <command>   # non-interactive (works on both servers, NOPASSWD)
```

### Critical Paths

| Path | Purpose |
|---|---|
| `/opt/autosu-studio/` | App code (prod instance on dev box OR prod server) |
| `/opt/autosu-studio-dev/` | App code (dev instance on dev box only) |
| `/opt/autosu-studio/.env`, `/opt/autosu-studio-dev/.env` | Secrets (chmod 600) |
| `/opt/autosu-studio/data/uploads/`, `/opt/autosu-studio-dev/data/uploads/` | Uploaded videos |
| `/opt/autosu-studio/data/outputs/`, `/opt/autosu-studio-dev/data/outputs/` | Burned outputs |
| `/opt/autosu-studio/data/cache/`, `/opt/autosu-studio-dev/data/cache/` | HF model cache |
| `/opt/autosu-studio/models/`, `/opt/autosu-studio-dev/models/` | Model weights (5+ GB) |
| `/etc/systemd/system/autosu-studio.service` | Service unit (prod) |
| `/etc/systemd/system/autosu-studio-dev.service` | Service unit (dev instance on dev box) |
| `/etc/nginx/sites-enabled/freesub.cutdee.com.*.conf` | nginx configs (prod only) |
| `/var/log/journal/` | systemd journal (logs) |

### Live URLs

| URL | Purpose |
|---|---|
| `https://freesub.cutdee.com` | Production app |
| `https://freesub.cutdee.com/healthz` | Health check (prod) |
| `http://192.168.1.42:55501/healthz` | Health check (prod instance on dev box, LAN) |
| `http://192.168.1.42:44441/healthz` | Health check (dev instance on dev box, LAN) |
| `https://freesub.cutdee.com/manual/` | User manual |
| `https://freesub.cutdee.com/proposal/` | Project proposal |
| `https://tt2026online-v3-dev.sj88ai.com` | Dev instance |

---

## Daily Checks

### Morning (5 min)

```bash
# === Prod (freesub.cutdee.com) ===
sudo systemctl status autosu-studio.service
curl -s https://freesub.cutdee.com/healthz | jq
sudo journalctl -u autosu-studio --since "24 hours ago" --priority err

# === Dev box (sj88ai, 192.168.1.42) — both instances ===
sudo systemctl status autosu-studio.service autosu-studio-dev.service
curl -s http://192.168.1.42:55501/healthz | jq
curl -s http://192.168.1.42:44441/healthz | jq
sudo journalctl -u autosu-studio.service -u autosu-studio-dev.service --since "24 hours ago" --priority err

# Disk + GPU (both servers)
df -h /opt
nvidia-smi --query-gpu=memory.used,memory.total,utilization.gpu --format=csv
```

**Healthy output:**
```json
// /healthz
{"status": "ok", "version": "1.4.2", "uptime_sec": 86400}

// nvidia-smi
memory.used [MiB], memory.total [MiB], utilization.gpu [%]
2337, 6144, 0
```

### Weekly (15 min)

```bash
# 1. Check disk growth
du -sh /opt/autosu-studio/data/uploads/ /opt/autosu-studio/data/outputs/

# 2. Database size
mysql -h <mysql-host> -u autosu -p -e "
  SELECT
    table_name,
    ROUND(data_length/1024/1024, 2) AS data_mb,
    table_rows
  FROM information_schema.tables
  WHERE table_schema = 'autosu'
  ORDER BY data_length DESC;
"

# 3. Pending jobs count (should be 0 or small)
mysql -h <mysql-host> -u autosu -p -e "
  SELECT status, COUNT(*) FROM autosu.jobs
  WHERE created_at > NOW() - INTERVAL 1 DAY
  GROUP BY status;
"

# 4. SSL cert expiry
echo | openssl s_client -servername freesub.cutdee.com -connect freesub.cutdee.com:443 2>/dev/null | openssl x509 -noout -dates
```

### Monthly (1 hour)

- [ ] Run `mysqldump` backup, store in cold storage
- [ ] Review `/opt/autosu-studio/data/uploads/` for orphaned files (> 30 days old, no job reference)
- [ ] Review error rate in last 30 days
- [ ] Check for OS security updates: `sudo apt list --upgradable`
- [ ] Check certbot auto-renew: `sudo certbot renew --dry-run`

---

## Service Management

### systemd commands

```bash
# Status
sudo systemctl status autosu-studio.service

# Start / Stop / Restart
sudo systemctl start autosu-studio.service
sudo systemctl stop autosu-studio.service
sudo systemctl restart autosu-studio.service

# Reload config (.env) without restart
sudo systemctl reload autosu-studio.service  # if supported
# Otherwise: restart (1s downtime)

# Enable / Disable on boot
sudo systemctl enable autosu-studio.service
sudo systemctl disable autosu-studio.service

# List all services
sudo systemctl list-units --type=service --state=running | grep autosu
```

### nginx commands

```bash
# Status
sudo systemctl status nginx

# Reload config (no downtime)
sudo nginx -t && sudo systemctl reload nginx

# Restart
sudo systemctl restart nginx

# Test config
sudo nginx -t

# View active sites
ls -la /etc/nginx/sites-enabled/
```

### certbot commands

```bash
# List certs
sudo certbot certificates

# Renew all (manual)
sudo certbot renew

# Dry-run renew
sudo certbot renew --dry-run

# Add new domain
sudo certbot --nginx -d newdomain.com
```

---

## Log Inspection

### systemd journal (primary log)

```bash
# Last 100 lines
sudo journalctl -u autosu-studio -n 100

# Follow (real-time)
sudo journalctl -u autosu-studio -f

# Last hour
sudo journalctl -u autosu-studio --since "1 hour ago"

# Today
sudo journalctl -u autosu-studio --since today

# Errors only
sudo journalctl -u autosu-studio -p err -n 50

# Between timestamps
sudo journalctl -u autosu-studio --since "2026-08-05 10:00" --until "2026-08-05 11:00"

# By PID
sudo journalctl _PID=12345
```

### Application logs (if enabled)

```bash
# Real-time log file (if redirected)
tail -f /opt/autosu-studio/logs/app.log

# Search for errors
grep -E "ERROR|Traceback" /opt/autosu-studio/logs/app.log | tail -20

# Last hour
find /opt/autosu-studio/logs/ -name "*.log" -mmin -60 -exec tail -f {} +
```

### nginx logs

```bash
# Access log
sudo tail -f /var/log/nginx/freesub.cutdee.com.access.log

# Error log
sudo tail -f /var/log/nginx/freesub.cutdee.com.error.log

# 404s
sudo grep " 404 " /var/log/nginx/freesub.cutdee.com.access.log | tail -20

# 502s (upstream errors — usually means FastAPI is down)
sudo grep " 502 " /var/log/nginx/freesub.cutdee.com.access.log | tail -20
```

### Filter by job ID

```bash
# All events for a specific job
sudo journalctl -u autosu-studio --since "1 day ago" | grep "abc-123-def"

# Or via DB
mysql -h <mysql-host> -u autosu -p -e "
  SELECT id, ts, level, message
  FROM autosu.job_events
  WHERE job_id = 'abc-123-def'
  ORDER BY id;
"
```

---

## Database Operations

### Connection

```bash
# From app server
mysql -h <mysql-host> -u autosu -p autosu

# From MySQL host
mysql -u root -p
USE autosu;
```

### Common queries

```sql
-- Current job counts
SELECT status, COUNT(*) FROM jobs
WHERE created_at > NOW() - INTERVAL 1 DAY
GROUP BY status;

-- Find a user's jobs
SELECT id, status, input_filename, progress_pct, error, created_at
FROM jobs
WHERE user_id = 158
ORDER BY created_at DESC
LIMIT 20;

-- Find stuck jobs (running > 30 min)
SELECT id, user_id, started_at, NOW() AS now
FROM jobs
WHERE status = 'running'
  AND started_at < DATE_SUB(NOW(), INTERVAL 30 MINUTE);

-- Find errored jobs (last 7 days)
SELECT id, error, COUNT(*) AS count
FROM jobs
WHERE status = 'error'
  AND created_at > DATE_SUB(NOW(), INTERVAL 7 DAY)
GROUP BY error
ORDER BY count DESC;

-- DB size
SELECT
  table_name,
  ROUND(data_length/1024/1024, 2) AS data_mb,
  ROUND(index_length/1024/1024, 2) AS index_mb
FROM information_schema.tables
WHERE table_schema = 'autosu';
```

### Manual state changes

```sql
-- Mark stuck job as error
UPDATE jobs
SET status = 'error',
    error = 'manual cleanup by admin',
    finished_at = NOW()
WHERE id = 'abc-123-def';

-- Re-queue an errored job
UPDATE jobs
SET status = 'pending', error = ''
WHERE id = 'abc-123-def';
-- Worker will pick it up on next poll

-- Delete a job (cascades to job_events)
DELETE FROM jobs WHERE id = 'abc-123-def';
-- Also delete files:
rm /opt/autosu-studio/data/uploads/158/abc-123-def/original.mp4
rm -rf /opt/autosu-studio/data/outputs/158/abc-123-def/
```

### Backup

```bash
# Full DB dump
mysqldump -h <mysql-host> -u autosu -p autosu > /backups/autosu-$(date +%Y%m%d).sql

# Compressed
mysqldump -h <mysql-host> -u autosu -p autosu | gzip > /backups/autosu-$(date +%Y%m%d).sql.gz

# Restore
gunzip < /backups/autosu-20260805.sql.gz | mysql -h <mysql-host> -u autosu -p autosu
```

---

## File System Operations

### Cleanup old uploads

```bash
# Dry run: show files > 30 days old
find /opt/autosu-studio/data/uploads/ -type f -mtime +30 -ls

# Delete
find /opt/autosu-studio/data/uploads/ -type f -mtime +30 -delete

# Or do it via DB (safer — checks job status):
# 1. Find jobs > 30 days old that are done/error
mysql -h <mysql-host> -u autosu -p autosu -e "
  SELECT id, user_id FROM jobs
  WHERE created_at < DATE_SUB(NOW(), INTERVAL 30 DAY)
    AND status IN ('done', 'error');
"

# 2. For each (id, user_id), rm files
# (use a script for automation)
```

### Disk space emergency

```bash
# What's using space?
du -h /opt/autosu-studio/data/* | sort -hr | head -20

# If uploads/ is huge, delete oldest:
ls -t /opt/autosu-studio/data/uploads/*/*/*.mp4 | tail -100 | xargs rm -f

# If outputs/ is huge:
ls -t /opt/autosu-studio/data/outputs/*/*/*/*.mp4 | tail -100 | xargs rm -f

# If cache/ is huge (HF model re-downloads):
du -h /opt/autosu-studio/data/cache/* 2>/dev/null
# Usually safe to clear — will re-download
```

### Permission issues

```bash
# Fix ownership (if files end up as root)
sudo chown -R sj88:sj88 /opt/autosu-studio/data/
sudo chown -R sj88:sj88 /opt/autosu-studio/models/

# Fix perms
sudo chmod 600 /opt/autosu-studio/.env
sudo chmod 700 /opt/autosu-studio/data/uploads/
sudo chmod 755 /opt/autosu-studio/data/outputs/
```

---

## GPU / VRAM Management

### Check VRAM

```bash
# Quick
nvidia-smi --query-gpu=memory.used,memory.free,memory.total --format=csv,noheader

# Detailed
nvidia-smi
```

### Find VRAM hogs

```bash
# All processes using GPU
nvidia-smi pmon -c 1

# Sort by VRAM
nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv,noheader | sort -t, -k3 -hr
```

### Pathumma model loaded?

```bash
# Check if model is in process memory
ps -eo pid,rss,cmd | grep python | grep -v grep

# Or in app:
curl -s https://freesub.cutdee.com/api/autosu/runtime
# Returns: {model_loaded: "pathumma", vram_mb: 2337, ...}
```

### Kill a GPU process

```bash
# Find PID
nvidia-smi pmon -c 1

# Kill (graceful → force)
kill 12345
sleep 2
kill -9 12345  # if still alive
```

### Free VRAM without restart

```bash
# If model is stuck loaded:
# 1. Check if any job is running
mysql -h <mysql-host> -u autosu -p autosu -e "SELECT id FROM jobs WHERE status='running'"

# 2. If no, restart service to clean unload
sudo systemctl restart autosu-studio.service
# Model will be loaded on next job (1.5s)
```

---

## Deploy Code Changes

### Standard deploy (rsync + restart)

```bash
# From your dev machine, push code to server:
rsync -avz --delete \
  --exclude '.env' --exclude 'data/' --exclude 'models/' --exclude '.venv/' \
  /local/autosu-studio/ sj88@<vps-host>:/opt/autosu-studio/

# On server:
cd /opt/autosu-studio
source .venv/bin/activate
pip install -r requirements.txt  # if requirements changed
deactivate

# Restart
sudo systemctl restart autosu-studio.service

# Verify
curl -s https://freesub.cutdee.com/healthz
```

### Hot reload (dev only)

```bash
# In dev mode with debug enabled:
# uvicorn --reload  (auto-restart on .py change)
# Don't use in prod
```

### Rollback

```bash
# Tag a release before deploy
cd /opt/autosu-studio
git tag v1.4.2
git push origin v1.4.2

# To rollback:
git checkout v1.4.1
sudo systemctl restart autosu-studio.service
```

### Static files (manual, proposal)

```bash
# Update user manual
rsync -avz /local/autosu-studio/deploy/manual/ sj88@<vps-host>:/var/www/manual/
# nginx serves with 7-day cache — purge if needed:
# See TROUBLESHOOTING.md for cache purging
```

---

## Monitoring Setup

### 5-min cron (recommended)

Already deployed: `/etc/cron.d/autosu-monitor`

```bash
# View cron
cat /etc/cron.d/autosu-monitor

# Sample content:
*/5 * * * * sj88 /opt/autosu-studio/scripts/monitor.sh >> /var/log/autosu-monitor.log 2>&1
```

### Simple monitor script

```bash
#!/bin/bash
# /opt/autosu-studio/scripts/monitor.sh

# Check service
if ! systemctl is-active --quiet autosu-studio.service; then
  echo "[ALERT] autosu-studio.service is not active"
  sudo systemctl restart autosu-studio.service
  echo "[ACTION] restart attempted at $(date)"
fi

# Check health endpoint
HTTP_CODE=$(curl -sk -o /dev/null -w "%{http_code}" https://freesub.cutdee.com/healthz)
if [ "$HTTP_CODE" != "200" ]; then
  echo "[ALERT] /healthz returned $HTTP_CODE (expected 200)"
fi

# Check disk
DISK_PCT=$(df /opt | tail -1 | awk '{print $5}' | tr -d '%')
if [ "$DISK_PCT" -gt 90 ]; then
  echo "[ALERT] /opt is ${DISK_PCT}% full"
fi

# Check VRAM
VRAM_USED=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits)
if [ "$VRAM_USED" -gt 5500 ]; then
  echo "[WARN] GPU VRAM high: ${VRAM_USED} MiB"
fi
```

### Metrics endpoint

```bash
# Built-in:
curl https://freesub.cutdee.com/api/dashboard/stats
# Returns: job counts, user counts, output bytes, etc.

curl https://freesub.cutdee.com/api/autosu/runtime
# Returns: model loaded, VRAM, queue size
```

---

## Scaling Operations

### Vertical scale (bigger GPU)

```bash
# 1. Stop service
sudo systemctl stop autosu-studio.service

# 2. Verify all jobs done
mysql -h <mysql-host> -u autosu -p autosu -e "SELECT COUNT(*) FROM jobs WHERE status='running'"

# 3. Migrate to bigger instance
# (depends on VPS provider — usually reinstall + restore from snapshot)

# 4. Start service
sudo systemctl start autosu-studio.service
```

### Horizontal scale (multiple workers)

Currently: 1 worker thread, 1 job at a time. To scale to 2-3:

```bash
# Edit .env
APP_WORKER_MAX_CONCURRENCY=2  # ⚠️ uses 2x VRAM — may not fit

# ⚠️ Only do this if:
# - VRAM > 12 GB (e.g., A4000, A5000, A100)
# - No other GPU processes
# - Tested OOM-free with Pathumma x2
```

### Load balance (multiple VPS)

Requires:
- Shared DB (or replication)
- Shared storage (NFS, S3, or rsync)
- Load balancer (nginx upstream, Caddy, HAProxy)

**Out of scope for current single-VPS deploy.**

---

## Emergency Procedures

### Service won't start

```bash
# 1. Check status
sudo systemctl status autosu-studio.service

# 2. Get error
sudo journalctl -u autosu-studio -n 50 --no-pager

# Common causes:
# - Port 55501 already in use: sudo lsof -i :55501
# - .env missing: ls -la /opt/autosu-studio/.env
# - Python module missing: source .venv/bin/activate && python -c "import app.main"
# - DB connection failed: mysql -h <mysql-host> -u autosu -p
```

### Service keeps restarting

```bash
# Rate limit: systemd may stop restarting if too many crashes
sudo systemctl reset-failed autosu-studio.service
sudo systemctl start autosu-studio.service
```

### Out of disk

```bash
# 1. Find biggest files
du -h /opt/autosu-studio/data/* 2>/dev/null | sort -hr | head -10

# 2. Quick wins
rm -rf /opt/autosu-studio/data/cache/*  # HF cache (re-downloads)
rm -rf /tmp/*  # temp files

# 3. Old outputs
find /opt/autosu-studio/data/outputs/ -mtime +30 -name "*.mp4" -delete

# 4. Old uploads
find /opt/autosu-studio/data/uploads/ -mtime +30 -name "*.mp4" -delete
```

### OOM (out of memory)

```bash
# 1. Check dmesg
dmesg | grep -i "out of memory" | tail

# 2. Check current usage
free -h
ps -eo pid,rss,cmd --sort -rss | head

# 3. Kill the biggest Python process
# (the app or a runaway ffmpeg)
```

### Database unreachable

```bash
# 1. Test connection
mysql -h <mysql-host> -u autosu -p -e "SELECT 1"

# 2. If timeout, check if MySQL host is up
ping <mysql-host>

# 3. Fall back to SQLite
sudo systemctl stop autosu-studio.service
# Edit .env: DB_BACKEND=sqlite
# Note: this loses MySQL data unless you dump/restore
sudo systemctl start autosu-studio.service

# 4. Fix MySQL, switch back
```

### Cert expired

```bash
# Manual renew
sudo certbot renew --force-renewal
sudo systemctl reload nginx

# Verify
echo | openssl s_client -servername freesub.cutdee.com -connect freesub.cutdee.com:443 2>/dev/null | openssl x509 -noout -dates
```

### GPU stuck / CUDA error

```bash
# 1. Reset GPU
sudo nvidia-smi --gpu-reset  # if no running process

# 2. Restart service
sudo systemctl restart autosu-studio.service

# 3. Reboot as last resort
sudo reboot
```

---

## Routine Maintenance

### Weekly

- [ ] Check `/var/log` size
- [ ] Review error logs
- [ ] Verify cron jobs ran
- [ ] Check disk usage

### Monthly

- [ ] `apt update && apt upgrade` (security patches)
- [ ] `certbot renew --dry-run`
- [ ] MySQL backup test (restore to a test DB)
- [ ] Review user feedback / support tickets

### Quarterly

- [ ] Rotate old data (> 90 days)
- [ ] Review VRAM/CPU trends (sizing decisions)
- [ ] Update dependencies: `pip list --outdated`
- [ ] Re-test failover / restore procedure
- [ ] Renew domain (if applicable)

### Yearly

- [ ] OS upgrade (LTS if applicable)
- [ ] Rotate secrets (DB password, API keys, JWT secret)
- [ ] Renew SSL cert (auto via certbot)
- [ ] Capacity review

---

## Related Documents

- **ARCHITECTURE.md** — System overview
- **DATABASE.md** — Schema, queries
- **TROUBLESHOOTING.md** — Issue cookbook
- **CHANGELOG.md** — Version history
- **CONTRIBUTING.md** — How to make changes
- **SECURITY.md** — Secrets handling
