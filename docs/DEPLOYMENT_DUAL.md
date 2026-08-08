# 🚀 Dual-Deployment Guide — AutoSu Studio (2 servers)

> **⚠️ IMPORTANT:** AutoSu Studio runs on **TWO separate VPS servers** (as of 2026-08-08).
> **Don't forget** when troubleshooting, deploying, or planning capacity.

> **Last updated:** 2026-08-08
> **Audience:** DevOps, SRE, anyone deploying or troubleshooting AutoSu Studio

---

## 📋 TL;DR — Quick Reference

| | **Production (FREE/Standard)** | **VIP (Premium)** |
|---|---|---|
| **Domain** | `freesub.cutdee.com` | **`vipsub.cutdee.com`** |
| **Server IP** | `157.85.107.40` | `110.164.146.205` |
| **Hostname** | `ubuntu24` (or similar) | `limitrack` |
| **User** | `sj88` | `sj88backup02` |
| **Web server** | nginx 1.24 | **Caddy 2.6.2** |
| **Service** | `autosu-studio.service` | `autosu-studio.service` |
| **API port** | `127.0.0.1:55501` | `127.0.0.1:55440` |
| **GPU** | RTX 3050 6GB | **RTX 5060 Ti 16GB** |
| **VRAM budget** | tight (6GB total) | comfortable (16GB total) |
| **Processing (cached)** | 22.7s | **7.6-10.9s** ⚡ |
| **RTF** | 1.15x | **0.32x** (3x realtime) |
| **MySQL** | 62.84.178.0:3306 | **127.0.0.1:3306** (local) |
| **DB name** | `autosu` | `autosu` |
| **DB user** | `autosu` | `autosu` (new pwd) |
| **Env file** | `/opt/autosu-studio/.env` | **`/etc/autosu-studio.env`** |
| **Code root** | `/opt/autosu-studio/` | `/opt/autosu-studio/current` (symlink) |
| **Releases** | single dir (no versioning) | `releases/v1.0.0_.../` |
| **Service user** | `sj88` (root) | `autosu-studio` (uid 993, dedicated) |
| **Logs** | `/opt/autosu-studio/logs/` | `/var/log/autosu-studio/` |
| **Data dir** | `/opt/autosu-studio/data/` | `/var/lib/autosu-studio/{db,uploads,outputs,logs}/` |

---

## 🖥️ Server 1: Production (157.85.107.40) — freesub.cutdee.com

### SSH
```bash
ssh sj88@157.85.107.40
# password: BsNmc0$TSt$e  (in single quotes!)
```

### Service
- **Service:** `autosu-studio.service`
- **Working dir:** `/opt/autosu-studio/`
- **Start:** `sudo systemctl start autosu-studio`
- **Logs:** `sudo journalctl -u autosu-studio -f`

### Stack
- **Web:** nginx 1.24 (SSL via certbot/Let's Encrypt)
- **API:** uvicorn at `127.0.0.1:55501` (loopback only)
- **DB:** MySQL at `62.84.178.0:3306` (SHARED with subcut/other apps)
- **GPU:** RTX 3050 6GB (shared with user's dubbing service)

### Config
- **Env:** `/opt/autosu-studio/.env` (chmod 600, owned by sj88)
- **Static docs:** `/var/www/manual/`, `/var/www/proposal/`
- **Model:** `/opt/autosu-studio/models/pathumma/` (2.9GB, single copy)

### DNS
- `freesub.cutdee.com` → `157.85.107.40` (Cloudflare, DNS-only)

### Performance (cached Pathumma)
- **Cold start (1st job):** ~31.8s
- **Subsequent:** ~22.7s (RTF 1.15x)

---

## 🖥️ Server 2: VIP (110.164.146.205) — vipsub.cutdee.com

### SSH
```bash
ssh sj88backup02@110.164.146.205
# password: Bk22832bfbf315d528920a33ad96f7f0b467e04402
```

### Service
- **Service:** `autosu-studio.service` (API) + `autosu-studio-worker.service` (worker)
- **Working dir:** `/opt/autosu-studio/current` (symlink to release)
- **Start:** `sudo systemctl start autosu-studio autosu-studio-worker`
- **Logs:** `tail -f /var/log/autosu-studio/{api,worker}.log`

### Stack
- **Web:** **Caddy 2.6.2** (auto-SSL via ACME)
- **API:** uvicorn at `127.0.0.1:55440` (loopback only)
- **DB:** MariaDB at `127.0.0.1:3306` (LOCAL, dedicated to autosu)
- **GPU:** **RTX 5060 Ti 16GB** (idle, plenty of VRAM)

### Config
- **Env:** `/etc/autosu-studio.env` (chmod 600, root-owned, sourced by systemd)
- **Static docs:** N/A (served from FastAPI)
- **Model:** `/opt/autosu-studio/models/pathumma/` (2.9GB, symlinked from `current/models/`)
- **Service user:** `autosu-studio` (uid 993, dedicated, no sudo)
- **Releases:** `/opt/autosu-studio/releases/v1.0.0_20260808_HHMMSS_xxxx/`

### DNS
- `vipsub.cutdee.com` → `110.164.146.205` (Cloudflare, DNS-only)

### Performance (cached Pathumma)
- **Cold start (1st job):** ~10.9s
- **Subsequent:** ~7.6-7.7s (**RTF 0.32x**, 3x realtime)
- **VRAM headroom:** 16GB - 3GB (Pathumma) = 13GB free for concurrent jobs

---

## 🏗️ Server 2 (VIP) — Deployment Reference (created 2026-08-08)

> **Use this section when re-deploying or fixing Server 2.**

### Directory layout
```
/opt/autosu-studio/
  current → releases/v1.0.0_20260808_054000_initial  (symlink)
  releases/
    v1.0.0_20260808_054000_initial/   (code + .venv)
  models/
    pathumma/                         (2.9GB Pathumma model)
  current/models/pathumma → /opt/autosu-studio/models/pathumma  (symlink)

/etc/
  autosu-studio.env                   (chmod 600, root-owned)
  systemd/system/
    autosu-studio.service             (FastAPI on 55440)
    autosu-studio-worker.service      (background worker)
  caddy/sites-enabled/
    vipsub.cutdee.com.caddy            (reverse proxy config)

/var/lib/autosu-studio/
  db/         (MySQL on localhost)
  uploads/    (raw uploaded files)
  outputs/    (generated SRT/ASS/MP4)
  logs/       (optional internal logs)

/var/log/autosu-studio/
  api.log, api.err.log
  worker.log, worker.err.log
```

### MariaDB setup
- **DB:** `autosu` (utf8mb4)
- **User:** `autosu@127.0.0.1`
- **Password:** (32-char random, in `/etc/autosu-studio.env` only)
- **Created via:** `mariadb -u root -e "CREATE DATABASE autosu..."`

### Important: model path symlink
The app code resolves the model path as `<current>/models/pathumma`, but we
rsynced to `/opt/autosu-studio/models/pathumma`. So we need a symlink:
```bash
ln -sfn /opt/autosu-studio/models/pathumma /opt/autosu-studio/current/models/pathumma
```

### Critical: MySQL schema defaults
The app's `app/db.py` has TWO `CREATE TABLE IF NOT EXISTS jobs (...)` statements:
- **First (SQLite):** has `DEFAULT ''` on all TEXT NOT NULL columns ✅
- **Second (MySQL):** MISSING defaults on some columns ❌

**Fix:** patch `app/db.py` MySQL section to add defaults to all NOT NULL TEXT columns:
```python
input_path      TEXT NOT NULL DEFAULT '',
input_filename  VARCHAR(255) NOT NULL DEFAULT '',
settings_json   TEXT NOT NULL DEFAULT '{}',
progress_msg    TEXT NOT NULL DEFAULT '',
error           TEXT NOT NULL DEFAULT '',
output_paths    TEXT NOT NULL DEFAULT '[]',
output_zip_path TEXT NOT NULL DEFAULT '',
created_at      VARCHAR(64) NOT NULL DEFAULT '',
```

**Then drop tables and let init_schema recreate:**
```sql
DROP TABLE IF EXISTS job_events; DROP TABLE IF EXISTS jobs; DROP TABLE IF EXISTS batches;
```
Then restart service — init_schema() will recreate with proper defaults.

### Caddy config
File: `/etc/caddy/sites-enabled/vipsub.cutdee.com.caddy`
```caddy
http://vipsub.cutdee.com {
    redir https://vipsub.cutdee.com{uri} permanent
}

https://vipsub.cutdee.com {
    encode zstd gzip
    request_body { max_size 2048MB }
    reverse_proxy 127.0.0.1:55440 {
        transport http {
            dial_timeout 10s
            read_timeout 3600s
            write_timeout 3600s
        }
    }
    header {
        Strict-Transport-Security "max-age=31536000; includeSubDomains"
        X-Content-Type-Options "nosniff"
        X-Frame-Options "SAMEORIGIN"
        Referrer-Policy "strict-origin-when-cross-origin"
    }
    log {
        output file /var/log/caddy/vipsub.cutdee.com.access.log {
            roll_size 20MiB
            roll_keep 10
            roll_keep_for 720h
        }
        format json
    }
}
```

### Caddy commands
```bash
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl reload caddy
sudo systemctl status caddy
```

### Existing Caddy sites on limitrack (do NOT touch)
- `autosub.cutdee.com` (sj88-subpro on 8766)
- `tt2026online*.sj88ai.com` (V1/V2/V3/V4)
- `green-gpu.sj88ai.com` (55000)
- `greenlnw.sj88ai.com` (21011)
- `automixsj88-jsv2.sj88ai.com` (20001)
- `uptime2.sj88ai.com` (8788)
- `namnan.co.th` (SPA)

### Pathumma model rsync (2.9GB, 38 MB/s)
```bash
# Write prod password to a file (avoid shell escaping issues)
echo 'BsNmc0$TSt$e' > /tmp/prodpw && chmod 600 /tmp/prodpw

# rsync from prod
rsync -avz --progress -e "sshpass -f /tmp/prodpw ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null" \
  sj88@157.85.107.40:/opt/autosu-studio/models/pathumma/ \
  /opt/autosu-studio/models/pathumma/

rm -f /tmp/prodpw
```

---

## 🔧 Common Operations

### Check which server is which
```bash
# Production
curl -s https://freesub.cutdee.com/healthz | python3 -c "import json,sys; d=json.load(sys.stdin); print(d.get('version'))"

# VIP
curl -s https://vipsub.cutdee.com/healthz | python3 -c "import json,sys; d=json.load(sys.stdin); print(d.get('version'))"
```

### View real-time logs
```bash
# Production
ssh sj88@157.85.107.40 'sudo journalctl -u autosu-studio -f'

# VIP
ssh sj88backup02@110.164.146.205 'sudo tail -f /var/log/autosu-studio/api.log'
```

### Restart service
```bash
# Production
ssh sj88@157.85.107.40 'echo BsNmc0$TSt$e | sudo -S systemctl restart autosu-studio'

# VIP
ssh sj88backup02@110.164.146.205 'echo Bk22832bfbf315d528920a33ad96f7f0b467e04402 | sudo -S systemctl restart autosu-studio autosu-studio-worker'
```

### Check GPU usage
```bash
# Both servers
ssh USER@SERVER 'nvidia-smi --query-gpu=memory.free,memory.used --format=csv'
```

### Test DB connection
```bash
# Production (remote DB)
ssh sj88@157.85.107.40 'sudo mariadb -u autosu -p<PWD> -h 62.84.178.0 autosu -e "SELECT 1"'

# VIP (local DB)
ssh sj88backup02@110.164.146.205 'sudo mariadb -u autosu -p<PWD> autosu -e "SELECT 1"'
```

---

## 🚨 DO NOT FORGET

### Critical differences that bite you

1. **Pathumma model path:**
   - Production: `/opt/autosu-studio/models/pathumma/` (direct)
   - VIP: `/opt/autosu-studio/models/pathumma/` + symlink at `current/models/pathumma`

2. **Web server:**
   - Production: **nginx** (config in `/etc/nginx/sites-enabled/`)
   - VIP: **Caddy** (config in `/etc/caddy/sites-enabled/*.caddy`)

3. **DB location:**
   - Production: **REMOTE** MySQL at 62.84.178.0:3306 (shared)
   - VIP: **LOCAL** MariaDB at 127.0.0.1:3306 (dedicated)

4. **Env file location:**
   - Production: `/opt/autosu-studio/.env` (read by Python directly)
   - VIP: `/etc/autosu-studio.env` (sourced by systemd EnvironmentFile)

5. **Service user:**
   - Production: runs as `sj88` (root-ish, has sudo)
   - VIP: runs as `autosu-studio` (dedicated, no sudo)

6. **API port:**
   - Production: **55501**
   - VIP: **55440**

7. **GPU memory:**
   - Production: 6GB (tight, OOM possible with concurrent jobs)
   - VIP: 16GB (plenty, can run multiple jobs in parallel)

### Things to remember about VIP
- **Caddy** uses ACME HTTP-01 for SSL — DNS must point to server BEFORE Caddy tries
- **MariaDB** on localhost is fine for a single app, but no shared access from other servers
- **Releases** are versioned (v1.0.0_20260808_xxx) — easy rollback
- **MySQL schema fix** — `app/db.py` MySQL CREATE TABLE needs DEFAULT '' on all NOT NULL columns
- **dbutils** pip package — must be installed (`pip install dbutils`)

---

## 📊 Performance Comparison

| Metric | freesub.cutdee.com (RTX 3050) | vipsub.cutdee.com (RTX 5060 Ti) | Speedup |
|---|---|---|---|
| Engine setup (cold) | 22s | 22s | 1.0x |
| Engine setup (cached) | ~0s | ~0s | 1.0x |
| Pathumma ASR | 7.2s | 4.2s | **1.7x** |
| ffmpeg nvenc burn | 4.6s | 2.5s | **1.8x** |
| **Processing (cached)** | **22.7s** | **7.6s** | **3.0x** ⚡ |
| RTF | 1.15x | **0.32x** | 3.6x |

---

## 🔄 Migration Plan (future)

When traffic shifts from freesub.cutdee.com to vipsub.cutdee.com:
1. Update Cloudflare DNS for `freesub.cutdee.com` → `110.164.146.205`
2. Verify SSL cert works for both names on the VIP Caddy config
3. Keep `vipsub.cutdee.com` as legacy alias
4. Eventually retire the old server

OR keep both for tiered service:
- `freesub.cutdee.com` → free/standard users
- `vipsub.cutdee.com` → VIP/pro users (premium GPU)

---

## 📞 Emergency Contact / Recovery

### If Server 1 (production) is down
- Check `https://freesub.cutdee.com` health
- Check SSH access: `ssh sj88@157.85.107.40`
- Restart: `sudo systemctl restart autosu-studio`
- If GPU broken, redirect DNS to Server 2 (VIP)

### If Server 2 (VIP) is down
- Check `https://vipsub.cutdee.com` health
- Check SSH access: `ssh sj88backup02@110.164.146.205`
- Restart both: `sudo systemctl restart autosu-studio autosu-studio-worker`
- Check Caddy: `sudo systemctl status caddy`
- If Caddy is broken: `sudo caddy validate --config /etc/caddy/Caddyfile`

### Quick redeploy of VIP
If Server 2 needs full rebuild, follow `/workspace/docs/reports/autosu_deploy_plan_limitrack_20260808/plan.md`

---

## 📝 Deployment History

| Date | Event | Server |
|---|---|---|
| 2026-08-04 | AutoSu Studio first deployed | 157.85.107.40 |
| 2026-08-08 | VIP tier deployed on RTX 5060 Ti 16GB | 110.164.146.205 |
| TBD | Migration to VIP-only? | TBD |

---

**🔥 KEEP THIS DOC UPDATED when adding new servers or services!**
