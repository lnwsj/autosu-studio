# 💾 Backup & Disaster Recovery

> **Audience:** SRE, anyone responsible for data durability.
> **Last updated:** 2026-08-05
>
> ⚠️ **LEGACY DOC — describes v1.x MySQL `mysqldump` workflow.**
> For v2.0.0 `aisub.cutdee.com` (SQLite WAL), use:
> ```bash
> # Hot backup (safe — SQLite uses WAL)
> sudo systemctl stop aisub-studio.service
> sudo -u sj88 sqlite3 /var/lib/aisub-studio/autosu.db \
>   ".backup '/var/backups/aisub-studio/$(date -u +%Y%m%dT%H%M%SZ)_aisub.db'"
> sudo systemctl start aisub-studio.service
>
> # Offsite via rsync (per RUNBOOK.md retention policy)
> sudo rsync -av /var/backups/aisub-studio/ \
>   backup-host:/srv/backups/aisub-studio/
> ```
> Production already runs this — see
> [`docs/reports/aisub_production_final_20260806_011945/`](reports/aisub_production_final_20260806_011945/report.md)
> for the latest backup stamp (`/var/backups/aisub-studio/20260805T181759Z_aisub_20260806_010302/`).
> Full operational playbook: [`RUNBOOK.md`](../RUNBOOK.md) § "Backup before mutate".

---

## 📋 Table of Contents

1. [Overview](#overview)
2. [What to Back Up](#what-to-back-up)
3. [Backup Strategy](#backup-strategy)
4. [MySQL Backup](#mysql-backup)
5. [File System Backup](#file-system-backup)
6. [Model Files Backup](#model-files-backup)
7. [Configuration Backup](#configuration-backup)
8. [Restore Procedures](#restore-procedures)
9. [Disaster Recovery](#disaster-recovery)
10. [Testing Backups](#testing-backups)
11. [Storage Options](#storage-options)

---

## Overview

### RPO and RTO targets

| Tier | RPO (max data loss) | RTO (max downtime) | Cost |
|---|---|---|---|
| **Database** | 24 hours | 1 hour | Low (cron + dump) |
| **Uploads** | 24 hours | 4 hours | Medium (rsync + cron) |
| **Outputs** | 7 days | 4 hours | Medium (rsync + cron) |
| **Models** | 30 days | 24 hours | Low (just re-download) |
| **Config** | Immediate (git) | 5 min | Low (git push) |

### Current setup

- **MySQL:** Cron 3 AM daily, dump to local + remote
- **Files:** Not currently backed up (TODO)
- **Models:** Not backed up (re-downloadable)
- **Config:** Git (the whole repo)

---

## What to Back Up

### Critical (must have)

| Data | Location | Size | Frequency |
|---|---|---|---|
| MySQL database | `62.84.178.0:3306/autosu` | ~50 MB now | Daily |
| .env (secrets) | `/opt/autosu-studio/.env` | <1 KB | After every change (git) |
| systemd unit | `/etc/systemd/system/autosu-studio.service` | <5 KB | After every change (git) |
| nginx config | `/etc/nginx/sites-enabled/freesub.cutdee.com.*.conf` | ~10 KB | After every change (git) |

### Important (should have)

| Data | Location | Size | Frequency |
|---|---|---|---|
| User uploads | `/opt/autosu-studio/data/uploads/` | Variable (grows) | Daily |
| Output files | `/opt/autosu-studio/data/outputs/` | Variable (grows) | Daily |
| HF cache | `/opt/autosu-studio/data/cache/` | ~5 GB | Weekly |

### Nice to have

| Data | Location | Size | Frequency |
|---|---|---|---|
| Pathumma model | `/opt/autosu-studio/models/pathumma/` | 2.9 GB | After first download |
| Whisper models | `/opt/autosu-studio/models/whisper/` | varies | After first download |
| Logs | `/var/log/journal/` | variable | Weekly |

---

## Backup Strategy

### 3-2-1 Rule

- **3** copies of data
- **2** different storage types
- **1** offsite (different physical location)

For AutoSu Studio:

- **Copy 1:** Live (on VPS)
- **Copy 2:** Local backup (on VPS, different disk/dir)
- **Copy 3:** Offsite (S3 / Backblaze / second VPS)

### Backup schedule

```cron
# /etc/cron.d/autosu-backup

# Daily: MySQL dump + uploads + outputs
0 3 * * * sj88 /opt/autosu-studio/scripts/backup.sh daily

# Weekly: full sync to offsite
0 4 * * 0 sj88 /opt/autosu-studio/scripts/backup.sh weekly

# Monthly: long-term archive
0 5 1 * * sj88 /opt/autosu-studio/scripts/backup.sh monthly
```

---

## MySQL Backup

### Manual backup

```bash
# Full dump
mysqldump -h 62.84.178.0 -u autosu -p autosu > /backups/autosu-$(date +%Y%m%d-%H%M%S).sql

# Compressed
mysqldump -h 62.84.178.0 -u autosu -p autosu | gzip > /backups/autosu-$(date +%Y%m%d).sql.gz

# Specific tables only
mysqldump -h 62.84.178.0 -u autosu -p autosu users jobs job_events > /backups/autosu-critical-$(date +%Y%m%d).sql
```

### Automated backup script

Create `/opt/autosu-studio/scripts/backup-mysql.sh`:

```bash
#!/bin/bash
# /opt/autosu-studio/scripts/backup-mysql.sh
set -euo pipefail

BACKUP_DIR="/backups/mysql"
RETENTION_DAYS=30
DATE=$(date +%Y%m%d-%H%M%S)
FILENAME="autosu-${DATE}.sql.gz"

mkdir -p "$BACKUP_DIR"

# Dump
echo "[$(date)] Starting MySQL backup..."
mysqldump -h 62.84.178.0 -u autosu -p"$DB_PASSWORD" autosu | gzip > "$BACKUP_DIR/$FILENAME"

# Verify
if [ ! -s "$BACKUP_DIR/$FILENAME" ]; then
  echo "[$(date)] ERROR: backup file is empty!" >&2
  exit 1
fi

# Upload to offsite (S3 example)
aws s3 cp "$BACKUP_DIR/$FILENAME" "s3://autosu-backups/mysql/$FILENAME" || \
  echo "[$(date)] WARN: S3 upload failed, local backup only"

# Cleanup old
find "$BACKUP_DIR" -name "*.sql.gz" -mtime +$RETENTION_DAYS -delete

echo "[$(date)] MySQL backup complete: $FILENAME ($(du -h "$BACKUP_DIR/$FILENAME" | cut -f1))"
```

```bash
chmod +x /opt/autosu-studio/scripts/backup-mysql.sh
```

### MySQL restore

```bash
# From compressed dump
gunzip < /backups/mysql/autosu-20260805-030000.sql.gz | \
  mysql -h 62.84.178.0 -u autosu -p autosu

# Or from uncompressed
mysql -h 62.84.178.0 -u autosu -p autosu < /backups/mysql/autosu-20260805-030000.sql
```

### Point-in-time recovery (advanced)

For PITR, need:
1. MySQL binlogs enabled
2. Full backup as base
3. Apply binlogs from base to desired time

```bash
# Enable binlogs (in my.cnf)
[mysqld]
log-bin = /var/log/mysql/mysql-bin.log
expire_logs_days = 7
```

```bash
# Restore to specific time
mysqlbinlog --stop-datetime="2026-08-05 14:30:00" /var/log/mysql/mysql-bin.* | \
  mysql -h 62.84.178.0 -u autosu -p autosu
```

> **Currently NOT configured** — full daily backup only. Add PITR if needed.

---

## File System Backup

### What to back up

- `/opt/autosu-studio/data/uploads/` (input videos)
- `/opt/autosu-studio/data/outputs/` (output MP4s)
- `/opt/autosu-studio/data/cache/` (HF cache, re-downloadable)

### Strategy: rsync to second VPS

```bash
# /opt/autosu-studio/scripts/backup-files.sh
#!/bin/bash
set -euo pipefail

DEST="backup-user@backup-server.com:/backups/autosu/$(hostname)"
SOURCE="/opt/autosu-studio/data"

# Create dest dir
ssh backup-user@backup-server.com "mkdir -p /backups/autosu/$(hostname)"

# rsync (incremental, compressed)
rsync -avz --delete \
  --exclude 'cache/*' \
  --exclude 'triton_cache/*' \
  "$SOURCE/" "$DEST/"

echo "[$(date)] File backup complete"
```

### Alternative: tar + upload

```bash
#!/bin/bash
set -euo pipefail

BACKUP_DIR="/backups/files"
DATE=$(date +%Y%m%d)
ARCHIVE="autosu-files-${DATE}.tar.gz"

mkdir -p "$BACKUP_DIR"

# Tar (exclude cache, very large)
tar -czf "$BACKUP_DIR/$ARCHIVE" \
  --exclude='/opt/autosu-studio/data/cache' \
  --exclude='/opt/autosu-studio/data/triton_cache' \
  /opt/autosu-studio/data/uploads \
  /opt/autosu-studio/data/outputs

# Verify
if [ ! -s "$BACKUP_DIR/$ARCHIVE" ]; then
  echo "ERROR: empty archive" >&2
  exit 1
fi

# Upload to offsite
scp "$BACKUP_DIR/$ARCHIVE" backup-user@backup-server.com:/backups/autosu/

# Cleanup old (keep 7 days)
find "$BACKUP_DIR" -name "autosu-files-*.tar.gz" -mtime +7 -delete

echo "[$(date)] File backup complete: $ARCHIVE"
```

---

## Model Files Backup

### Strategy: Don't back up, re-download

Models are:
- Public (HF, OpenAI)
- Reproducible (deterministic download)
- Large (5+ GB total)

So instead of backing up, **re-download on restore**:

```bash
# /opt/autosu-studio/scripts/restore-models.sh
#!/bin/bash
set -euo pipefail

mkdir -p /opt/autosu-studio/models

# Pathumma
python3 -c "
from transformers import AutoModelForCausalLM
m = AutoModelForCausalLM.from_pretrained('nectec/Pathumma-asr-large-v3')
m.save_pretrained('/opt/autosu-studio/models/pathumma')
print('Pathumma downloaded')
"

# Whisper (only what's needed)
python3 -c "
import whisper
for size in ['tiny', 'base', 'small', 'medium']:
    whisper.load_model(size, download_root='/opt/autosu-studio/models/whisper')
    print(f'Whisper {size} downloaded')
"
```

### When to back up models instead

- You have custom fine-tuned models
- You have private models (not on HF)
- Network is slow / unreliable

In that case, `rsync` or `tar` the `models/` dir to backup.

---

## Configuration Backup

### What's config

- `.env` (secrets)
- systemd unit files
- nginx configs
- The whole repo (code)

### Strategy: Git (the whole repo is already in git)

```bash
# On the server, /opt/autosu-studio is NOT a git repo (it's a deploy target)
# But the code is in GitHub: https://github.com/lnwsj/autosu-studio

# To back up config from server:
cd /opt/autosu-studio

# Just the config files
tar -czf /backups/config-$(date +%Y%m%d).tar.gz \
  .env.example \
  env.prod.example \
  deploy/

# Push to git (if .env is encrypted)
git add deploy/
git commit -m "chore: backup config snapshot $(date +%Y%m%d)"
git push origin main
```

### .env backup (encrypted!)

```bash
# Using gpg to encrypt
gpg --symmetric --cipher-algo AES256 \
  -o /backups/env-$(date +%Y%m%d).gpg \
  /opt/autosu-studio/.env

# Decrypt
gpg -d /backups/env-20260805.gpg > /opt/autosu-studio/.env
chmod 600 /opt/autosu-studio/.env
```

Or use a password manager (1Password, Bitwarden) to store the .env contents.

---

## Restore Procedures

### Scenario 1: MySQL corruption (DB broken, files OK)

```bash
# 1. Stop service
sudo systemctl stop autosu-studio.service

# 2. Drop and recreate DB
mysql -h 62.84.178.0 -u root -p -e "DROP DATABASE autosu; CREATE DATABASE autosu;"

# 3. Restore from backup
gunzip < /backups/mysql/autosu-20260805-030000.sql.gz | \
  mysql -h 62.84.178.0 -u autosu -p autosu

# 4. Verify
mysql -h 62.84.178.0 -u autosu -p autosu -e "SELECT COUNT(*) FROM users;"

# 5. Start service
sudo systemctl start autosu-studio.service

# 6. Test
curl -s https://freesub.cutdee.com/healthz
```

### Scenario 2: VPS total loss (rebuild from scratch)

```bash
# 1. Provision new VPS (same IP or new)
# 2. Install OS, deps
sudo apt update && sudo apt install -y python3.12 python3.12-venv ffmpeg nginx certbot

# 3. Clone code
git clone git@github.com:lnwsj/autosu-studio.git /opt/autosu-studio
cd /opt/autosu-studio
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 4. Restore .env
# (from 1Password, gpg, etc.)
cp /path/to/backup/.env /opt/autosu-studio/.env
chmod 600 /opt/autosu-studio/.env

# 5. Restore MySQL
gunzip < /backups/mysql/autosu-latest.sql.gz | \
  mysql -h 62.84.178.0 -u autosu -p autosu

# 6. Restore files (uploads + outputs)
rsync -avz backup-server:/backups/autosu/data/ /opt/autosu-studio/data/

# 7. Restore configs
cp /path/to/backup/autosu-studio.service /etc/systemd/system/
cp /path/to/backup/freesub.cutdee.com.*.conf /etc/nginx/sites-enabled/

# 8. Re-download models
/opt/autosu-studio/scripts/restore-models.sh

# 9. Start service
sudo systemctl daemon-reload
sudo systemctl enable --now autosu-studio.service
sudo systemctl reload nginx

# 10. Verify
curl -s https://freesub.cutdee.com/healthz
```

### Scenario 3: Accidental data loss (delete jobs, users, etc.)

```bash
# 1. Identify what was lost
# 2. Stop service
sudo systemctl stop autosu-studio.service

# 3. Restore from backup BEFORE the loss
# Find backup timestamp before loss
ls -lt /backups/mysql/ | head

# Restore
gunzip < /backups/mysql/autosu-20260804-030000.sql.gz | \
  mysql -h 62.84.178.0 -u autosu -p autosu

# 4. Verify
mysql -h 62.84.178.0 -u autosu -p autosu -e "SELECT COUNT(*) FROM jobs WHERE created_at > '2026-08-05';"

# 5. Start
sudo systemctl start autosu-studio.service
```

### Scenario 4: Model file corruption

```bash
# 1. Verify corruption
source /opt/autosu-studio/.venv/bin/activate
python -c "
from transformers import AutoModelForCausalLM
m = AutoModelForCausalLM.from_pretrained('/opt/autosu-studio/models/pathumma')
"  # may raise error

# 2. Re-download
rm -rf /opt/autosu-studio/models/pathumma/
python -c "
from transformers import AutoModelForCausalLM
m = AutoModelForCausalLM.from_pretrained('nectec/Pathumma-asr-large-v3')
m.save_pretrained('/opt/autosu-studio/models/pathumma')
"

# 3. Restart service
sudo systemctl restart autosu-studio.service
```

---

## Disaster Recovery

### DR Plan Summary

| Scenario | RTO | Procedure |
|---|---|---|
| **MySQL down** | 1 hour | Restart MySQL, or restore from backup |
| **App host down** | 30 min | Provision new, restore files + DB + config |
| **MySQL host down** | 2 hours | Provision new MySQL, restore dump, update .env |
| **Data center outage** | 4 hours | Failover to backup VPS (if exists) |
| **Ransomware** | 24 hours | Restore from offsite backup, rotate all secrets |

### DR Drill (quarterly)

Test your backup + restore:

```bash
# 1. On a TEST VPS, restore latest backup
# 2. Verify all data present
mysql -e "SELECT COUNT(*) FROM users, jobs, job_events;"

# 3. Start service, test 1 job end-to-end
# 4. Compare results to production
# 5. Document any issues
# 6. Fix issues, retest
```

### Offsite backup storage

Options (cheapest to most expensive):

1. **rsync.net** — $0.01/GB/month, rsync-native
2. **Backblaze B2** — $0.005/GB/month, S3-compatible
3. **AWS S3** — $0.023/GB/month, well-known
4. **Google Cloud Storage** — similar to S3
5. **Second VPS** — same cost as primary

For 100 GB of backups, Backblaze B2 is **$0.50/month** — very cheap.

---

## Testing Backups

### Why test

A backup you've never restored is a backup that doesn't work.

### What to test

1. **MySQL restore** — monthly, to a test DB
2. **File restore** — quarterly, to a test dir
3. **Full DR** — annually, to a test VPS
4. **Offsite restore** — quarterly, from offsite backup

### Test script

```bash
#!/bin/bash
# /opt/autosu-studio/scripts/test-backup.sh
set -euo pipefail

BACKUP_FILE="/backups/mysql/autosu-latest.sql.gz"
TEST_DB="autosu_test_$(date +%s)"

# 1. Verify backup file exists and is non-empty
if [ ! -s "$BACKUP_FILE" ]; then
  echo "FAIL: backup file missing or empty"
  exit 1
fi

# 2. Create test DB
mysql -h 62.84.178.0 -u autosu -p -e "CREATE DATABASE $TEST_DB;"

# 3. Restore
gunzip < "$BACKUP_FILE" | mysql -h 62.84.178.0 -u autosu -p "$TEST_DB"

# 4. Verify row counts
USERS=$(mysql -h 62.84.178.0 -u autosu -p -N -e "SELECT COUNT(*) FROM $TEST_DB.users;")
JOBS=$(mysql -h 62.84.178.0 -u autosu -p -N -e "SELECT COUNT(*) FROM $TEST_DB.jobs;")
EVENTS=$(mysql -h 62.84.178.0 -u autosu -p -N -e "SELECT COUNT(*) FROM $TEST_DB.job_events;")

echo "Restored: $USERS users, $JOBS jobs, $EVENTS events"

# 5. Compare to live
LIVE_JOBS=$(mysql -h 62.84.178.0 -u autosu -p -N -e "SELECT COUNT(*) FROM autosu.jobs;")
if [ "$JOBS" -lt "$((LIVE_JOBS - 100))" ]; then
  echo "WARN: backup is much smaller than live ($JOBS vs $LIVE_JOBS)"
fi

# 6. Cleanup
mysql -h 62.84.178.0 -u autosu -p -e "DROP DATABASE $TEST_DB;"

echo "Test complete: $BACKUP_FILE is valid"
```

Run monthly via cron, alert on failure.

---

## Storage Options

### Local backup (current)

```bash
# /backups/autosu/ on same VPS
# Pros: fast, simple
# Cons: same disk failure = lost backup

ls -la /backups/
# /backups/mysql/  - MySQL dumps
# /backups/files/  - File archives
```

### rsync.net (recommended)

```bash
# Sign up: https://www.rsync.net
# Pricing: $0.01/GB/month

# Setup
ssh-keygen -t ed25519 -f /root/.ssh/rsync_net
cat /root/.ssh/rsync_net.pub  # add to rsync.net

# Test
rsync -avz /backups/ user@user.rsync.net:autosu-backups/

# Cron
0 4 * * * rsync -avz --delete /backups/ user@user.rsync.net:autosu-backups/
```

### Backblaze B2

```bash
# Sign up: https://www.backblaze.com/b2
# Install aws cli (B2 is S3-compatible)

# Configure
aws configure  # enter B2 key/secret

# Create bucket
aws s3 mb s3://autosu-backups --endpoint-url https://s3.us-west-002.backblazeb2.com

# Sync
aws s3 sync /backups/ s3://autosu-backups/ --endpoint-url https://s3.us-west-002.backblazeb2.com

# Cron
0 4 * * * aws s3 sync /backups/ s3://autosu-backups/ --endpoint-url https://s3.us-west-002.backblazeb2.com
```

### Second VPS

If you have another VPS (e.g., for dev), use it as backup target:

```bash
# On backup VPS
sudo useradd -m backup-user
sudo mkdir -p /backups/autosu
sudo chown backup-user:backup-user /backups/autosu

# On primary VPS
rsync -avz /backups/ backup-user@backup-vps:/backups/autosu/
```

---

## Related Documents

- **RUNBOOK.md** — Daily ops, where backup fits
- **DATABASE.md** — Schema, MySQL details
- **TROUBLESHOOTING.md** — Data loss recovery
- **SECURITY.md** — Secret handling (for .env backup)
- **DEPLOYMENT_TOPOLOGY.md** — Where backup VPS lives
