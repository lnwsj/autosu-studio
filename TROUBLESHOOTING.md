# 🔧 AutoSu Studio — Troubleshooting Cookbook

> **Audience:** Anyone hitting an error. Each issue: **symptom → diagnosis → fix → verify**.
> **Last updated:** 2026-08-09 (v1.5.0 — Performance Optimization 4.73x)

---

## 📋 Table of Contents

1. [How to Use This Document](#how-to-use-this-document)
2. [Service Won't Start](#service-wont-start)
3. [502 Bad Gateway](#502-bad-gateway)
4. [Upload Fails](#upload-fails)
5. [Job Stuck in "pending"](#job-stuck-in-pending)
6. [Job Stuck in "running"](#job-stuck-in-running)
7. [Job Errors](#job-errors)
8. [Pathumma Model Issues](#pathumma-model-issues)
9. [Whisper Model Issues](#whisper-model-issues)
10. [CUDA / VRAM Errors](#cuda--vram-errors)
11. [pythainlp Errors](#pythainlp-errors)
12. [ffmpeg Errors](#ffmpeg-errors)
13. [M3 / Spellfix Errors](#m3--spellfix-errors)
14. [WebSocket Disconnects](#websocket-disconnects)
15. [Database Errors](#database-errors)
16. [Frontend Issues](#frontend-issues)
17. [Performance Issues](#performance-issues)
18. [Authentication Errors](#authentication-errors)
19. [v1.5.0 Tier 1-3+ Specific Issues](#v150-tier-1-3-specific-issues)

---

## How to Use This Document

When you hit an issue:

1. **Find the matching symptom** in the table of contents
2. **Read the diagnosis steps** — run them in order
3. **Apply the fix** that matches your findings
4. **Verify** the fix worked

If nothing here helps, capture the following before asking for help:

```bash
# 1. Last 200 log lines
sudo journalctl -u autosu-studio -n 200 --no-pager > /tmp/issue.log
sudo journalctl -u autosu-studio-dev -n 200 --no-pager >> /tmp/issue.log

# 2. Service status
sudo systemctl status autosu-studio.service autosu-studio-dev.service > /tmp/status.txt

# 3. Job row (if applicable, MySQL backend)
mysql -h <mysql-host> -u autosu -p autosu -e "SELECT * FROM jobs WHERE id='YOUR_JOB_ID' \G" > /tmp/job.txt

# 3b. Job row (if SQLite backend, e.g. dev box `sj88ai`)
sqlite3 /opt/autosu-studio/data/autosu.db "SELECT * FROM jobs WHERE id='YOUR_JOB_ID';"

# 4. Recent events
mysql -h <mysql-host> -u autosu -p autosu -e "SELECT * FROM job_events WHERE job_id='YOUR_JOB_ID' ORDER BY id" > /tmp/events.txt
```

---

## Service Won't Start

### Symptom

```bash
$ sudo systemctl status autosu-studio.service
● autosu-studio.service - ...
   Active: failed (Result: exit-code) since ...
```

### Diagnosis

```bash
# 1. Get error
sudo journalctl -u autosu-studio -n 30 --no-pager

# Common errors:
#   "Address already in use" → port conflict
#   "ModuleNotFoundError" → venv issue
#   "FileNotFoundError: .env" → missing env file
#   "Permission denied" → ownership issue
```

### Fixes

**Port conflict (55501 already in use):**
```bash
sudo lsof -i :55501
# Kill the process
sudo kill <PID>
# Or, if it's another service on the same port:
sudo systemctl stop <other-service>
sudo systemctl start autosu-studio.service
```

**Module not found:**
```bash
cd /opt/autosu-studio
source .venv/bin/activate
pip install -r requirements.txt
deactivate
sudo systemctl restart autosu-studio.service
```

**Missing .env:**
```bash
# .env is gitignored — recreate from env.prod.example
cp env.prod.example .env
# Edit with real values (or restore from your password manager)
chmod 600 .env
sudo systemctl restart autosu-studio.service
```

**Permission denied:**
```bash
sudo chown -R sj88:sj88 /opt/autosu-studio/
sudo chmod 600 /opt/autosu-studio/.env
sudo systemctl restart autosu-studio.service
```

**`Failed at step NAMESPACE spawning ... python: No such file or directory` (dev box `sj88ai`):**

The `ProtectSystem=strict` + `ReadWritePaths=/opt/autosu-studio/data /opt/autosu-studio/models`
directive requires those directories to exist before systemd tries to set up the namespace.
On a freshly-installed box, `models/` is missing until you create it:

```bash
sudo mkdir -p /opt/autosu-studio/{data/{uploads,outputs,cache,triton_cache,preview},models/{whisper,pathumma}}
sudo chown -R sj88:sj88 /opt/autosu-studio/{data,models}
sudo systemctl restart autosu-studio.service
```

The misleading `python: No such file or directory` is systemd's namespace step failing
*before* the process spawn, not a missing venv.

### Verify

```bash
curl -s https://<prod-domain>/healthz
# Or on the dev box:
curl -s http://192.168.1.42:55501/healthz
curl -s http://192.168.1.42:44441/healthz
# Should return: {"ok":true,"version":"0.1.0","db_ok":true,...}
```

---

## SQLite Placeholder Bug (`near "%": syntax error`)

### Symptom

Calling authenticated endpoints (e.g. `POST /api/preflight`, `GET /api/autosu/runtime`,
`GET /api/jobs`) returns:

```json
{"detail":"internal_server_error","message":"near \"%\": syntax error"}
```

### Diagnosis

`app/db.py._mysql_translate()` only translates `?` → `%s` for the MySQL backend.
When the backend is SQLite, queries that use raw `%s` placeholders (e.g.
`app/services/ratelimit_service.py:76`) fail because SQLite parses `%` as the modulo
operator.

```bash
sudo journalctl -u autosu-studio.service -n 50 --no-pager | grep -E "near|OperationalError"
```

### Fixes

**Workaround A — switch to MySQL** (recommended for prod):

```bash
sudo apt install mysql-client
# edit /opt/autosu-studio/.env:
#   DB_BACKEND=mysql
#   DB_HOST=<mysql-host>
#   DB_USER=autosu
#   DB_PASSWORD=<from password manager>
#   DB_NAME=autosu
sudo systemctl restart autosu-studio.service
```

**Workaround B — patch the offending query** (quick fix for SQLite-only dev):

```python
# app/services/ratelimit_service.py:76
# before:
"SELECT COUNT(*) AS n FROM jobs WHERE user_id = %s AND created_at >= %s"
# after:
"SELECT COUNT(*) AS n FROM jobs WHERE user_id = ? AND created_at >= ?"
```

Always pass params as a tuple/dict, never f-string them.

### Verify

```bash
TOKEN=$(curl -s -X POST http://127.0.0.1:55501/api/auth/guest | jq -r .access_token)
curl -s -H "Authorization: Bearer $TOKEN" http://127.0.0.1:55501/api/preflight | jq
# Should return 200 OK with preflight config, not a 500 with "near %"
```

---

## 502 Bad Gateway

### Symptom

```
https://<prod-domain> → 502 Bad Gateway
nginx/1.24.0
```

### Diagnosis

```bash
# 1. Is FastAPI up?
sudo systemctl status autosu-studio.service
curl -s http://127.0.0.1:55501/healthz

# 2. Check nginx upstream
sudo nginx -t
sudo tail -30 /var/log/nginx/<prod-domain>.error.log
```

### Fixes

**FastAPI not running:**
```bash
sudo systemctl start autosu-studio.service
sudo systemctl reload nginx
```

**nginx config error:**
```bash
sudo nginx -t  # shows syntax error
# Fix the config, then:
sudo systemctl reload nginx
```

**FastAPI crashed but service says "active":**
```bash
sudo systemctl restart autosu-studio.service
# If it keeps crashing, see "Service Won't Start" above
```

### Verify

```bash
curl -sI https://<prod-domain>
# Should return: 200 OK
```

---

## Upload Fails

### Symptom

- "Upload failed" toast in UI
- 413 Request Entity Too Large
- Upload hangs at 50%

### Diagnosis

```bash
# 1. Check nginx upload limit (default 1m)
grep "client_max_body_size" /etc/nginx/sites-enabled/<prod-domain>.*.conf

# 2. Check disk space
df -h /opt

# 3. Check upload dir permissions
ls -la /opt/autosu-studio/data/uploads/
```

### Fixes

**File too large (>1MB by nginx default):**
```bash
# Edit nginx config
sudo nano /etc/nginx/sites-enabled/<prod-domain>.ssl.conf
# Add: client_max_body_size 500m;  (in server block)

sudo nginx -t
sudo systemctl reload nginx
```

**Disk full:**
```bash
# See "Out of disk" in RUNBOOK.md
```

**Permission denied:**
```bash
sudo chown -R sj88:sj88 /opt/autosu-studio/data/
sudo chmod 755 /opt/autosu-studio/data/uploads/
```

**Upload hangs (network timeout):**
```bash
# Increase nginx timeouts
proxy_read_timeout 300s;
proxy_send_timeout 300s;
client_body_timeout 300s;
# Then: sudo systemctl reload nginx
```

### Verify

```bash
# Try uploading a small test file
# Should see "Upload complete" within 5s
```

---

## Job Stuck in "pending"

### Symptom

Job row in DB has `status='pending'` for > 1 minute. Worker should pick it up within 0.5s.

### Diagnosis

```bash
# 1. Is worker running?
ps -ef | grep "python.*main.py" | grep -v grep
# Or: ps -eo pid,cmd | grep "uvicorn\|fastapi" | grep -v grep

# 2. Check for any running job blocking
mysql -h <mysql-host> -u autosu -p autosu -e "
  SELECT id, user_id, started_at, status FROM jobs WHERE status='running';
"

# 3. Last worker log
sudo journalctl -u autosu-studio -n 50 | grep -i worker
```

### Fixes

**Worker thread died:**
```bash
sudo systemctl restart autosu-studio.service
# Worker restarts in lifespan startup
```

**A "running" job is stuck (blocking new claims):**
```sql
-- Mark as error to free the worker
UPDATE jobs
SET status='error', error='manually killed (was stuck)', finished_at=NOW()
WHERE id='STUCK_JOB_ID';
```

**Worker claiming logic broken (rare):**
```bash
# Check journal for errors
sudo journalctl -u autosu-studio --since "1 hour ago" -p err
# If you see "UPDATE failed" or similar, restart
sudo systemctl restart autosu-studio.service
```

### Verify

```bash
# Wait 1-2 seconds, then check status
mysql -h <mysql-host> -u autosu -p autosu -e "
  SELECT status, COUNT(*) FROM jobs
  WHERE user_id=158 AND created_at > NOW() - INTERVAL 5 MINUTE
  GROUP BY status;
"
# Should see: status='running' or 'done'
```

---

## Job Stuck in "running"

### Symptom

Job has `status='running'` for > 5 minutes (normal jobs are 30-90s).

### Diagnosis

```bash
# 1. Get latest events
mysql -h <mysql-host> -u autosu -p autosu -e "
  SELECT * FROM job_events WHERE job_id='YOUR_JOB_ID' ORDER BY id DESC LIMIT 10;
"

# 2. Check if process is still doing work
ps -ef | grep -E "ffmpeg|whisper|pathumma" | grep -v grep

# 3. Check VRAM
nvidia-smi --query-gpu=memory.used --format=csv,noheader
```

### Fixes

**ffmpeg subprocess hung:**
```bash
# Find ffmpeg
pgrep -f "ffmpeg.*subtitles"
# Kill it
kill <PID>
# Job will fail with error, mark it error:
mysql -h <mysql-host> -u autosu -p autosu -e "
  UPDATE jobs SET status='error', error='ffmpeg killed', finished_at=NOW()
  WHERE id='YOUR_JOB_ID';
"
```

**GPU OOM killed worker silently:**
```bash
dmesg | grep -i "killed process" | tail
# See CUDA / VRAM Errors below
```

**Worker thread died but job still marked running:**
```sql
UPDATE jobs
SET status='error',
    error='worker died, recovered at restart',
    finished_at=NOW()
WHERE id='YOUR_JOB_ID' AND status='running';
```

**Service is still running but worker lost track (rare):**
```bash
sudo systemctl restart autosu-studio.service
# On startup, recover_stale_jobs() marks running > 30 min as error
```

### Verify

```bash
# After fix, job should be 'error' or 'done'
mysql -h <mysql-host> -u autosu -p autosu -e "
  SELECT id, status, error FROM jobs WHERE id='YOUR_JOB_ID';
"
```

---

## Job Errors

### Symptom

`status='error'`, `error` column has a message.

### Common Errors

#### "Permission denied: '/home/sj88'"

**Cause:** pythainlp tries to write to `/home/sj88` (its default newmm dict path), but systemd `ProtectHome=true` blocks it.

**Fix:**
```bash
# Edit service unit
sudo systemctl edit autosu-studio.service
# Add:
[Service]
ReadWritePaths=/opt/autosu-studio /home/sj88
sudo systemctl daemon-reload
sudo systemctl restart autosu-studio.service
```

#### "No module named 'transformers'"

**Cause:** Pathumma needs `transformers` package; was not installed.

**Fix:**
```bash
cd /opt/autosu-studio
source .venv/bin/activate
pip install transformers torch soundfile
deactivate
sudo systemctl restart autosu-studio.service
```

#### "ffmpeg returned non-zero: Format not recognised" (MP4 → WAV)

**Cause:** soundfile can't read MP4 directly.

**Fix:** Already handled in code. If you see this, the ffmpeg call before soundfile failed. Check:
```bash
# Test manually
ffmpeg -i /opt/autosu-studio/data/uploads/USER/JOB/file.mp4 /tmp/test.wav
# If it fails, file is corrupt — re-upload
```

#### "worker timeout (5 min)"

**Cause:** Job took > 5 min. Likely large video + slow ASR.

**Fix:**
- Use smaller model (Pathumma or `small` instead of `large`)
- Reduce video size before upload
- Increase timeout in `app/core/autosu_engine.py` (line ~XXX, search "TIMEOUT")

#### "engine error: 'th'"

**Cause:** Bug in early Pathumma integration — function returned language as error.

**Fix:** Already fixed (commit 553fc80). If you see this on old code:
```python
# In app/core/autosu_engine.py, _extract_cues_pathumma():
# OLD (bug): return cues, detected_language
# NEW: return cues, ""  # empty string = no error
```

#### "VRAM exceeded"

**Cause:** Another process using GPU, or model too large.

**Fix:** See [CUDA / VRAM Errors](#cuda--vram-errors).

---

## Pathumma Model Issues

### Symptom

- "Failed to load model 'pathumma'"
- "Model file not found: model.safetensors"
- "Tokenizer missing"

### Diagnosis

```bash
# 1. Check if model files exist
ls -la /opt/autosu-studio/models/pathumma/

# 2. Check if model is cached
ls -la /opt/autosu-studio/data/cache/hub/

# 3. Test loading
cd /opt/autosu-studio
source .venv/bin/activate
python -c "
from transformers import AutoModelForCausalLM, AutoProcessor
m = AutoModelForCausalLM.from_pretrained('/opt/autosu-studio/models/pathumma')
print('OK')
"
```

### Fixes

**Model not downloaded:**
```bash
# Re-download (2.9 GB, takes 2-5 min)
source .venv/bin/activate
python -c "
from transformers import AutoModelForCausalLM
m = AutoModelForCausalLM.from_pretrained('nectec/Pathumma-asr-large-v3')
m.save_pretrained('/opt/autosu-studio/models/pathumma')
"
```

**Model file corrupt:**
```bash
# Re-download
rm -rf /opt/autosu-studio/models/pathumma/
# Then run above download command
```

**VRAM exceeded loading model (5.5 GB peak during load):**
- Stop dubbing service temporarily:
  ```bash
  sudo systemctl stop dubbing  # or whatever its name is
  ```
- Or wait for other GPU processes to finish

**Tokenizer missing:**
```bash
source .venv/bin/activate
python -c "
from transformers import AutoTokenizer
# Use openai/whisper as fallback tokenizer (Pathumma doesn't ship one)
AutoTokenizer.from_pretrained('openai/whisper-tiny').save_pretrained('/opt/autosu-studio/models/pathumma/')
"
```

### Verify

```bash
# Load a test
curl -X POST https://<prod-domain>/api/jobs \
  -H "Authorization: Bearer <pat>" \
  -F "file=@/tmp/test.mp4" \
  -F "settings={\"model_name\": \"pathumma\"}"
# Should reach status='done' in 30-60s
```

---

## Whisper Model Issues

### Symptom

- "Model 'large' too large for VRAM"
- "Failed to load 'small'"
- Slow transcription (> 2x video duration)

### Diagnosis

```bash
# Check VRAM
nvidia-smi --query-gpu=memory.free --format=csv,noheader
# large = 10GB, medium = 5GB, small = 2GB, base = 1GB, tiny = 0.5GB
```

### Fixes

**Model too large for VRAM:**
- Use Pathumma (2.3 GB, Thai-specialized) or smaller Whisper
- Edit settings: change model from `large` to `medium` or `small`
- Free VRAM: stop other GPU processes

**Model not downloaded:**
```bash
source /opt/autosu-studio/.venv/bin/activate
python -c "
import whisper
whisper.load_model('small', download_root='/opt/autosu-studio/models/whisper')
"
```

**Slow transcription:**
- Use smaller model
- Reduce video resolution before upload
- Enable GPU: `nvidia-smi` to verify CUDA visible

---

## CUDA / VRAM Errors

### Symptom

- "CUDA out of memory"
- "RuntimeError: CUDA error: device-side assert triggered"
- Job fails immediately on ASR

### Diagnosis

```bash
# 1. Current VRAM
nvidia-smi

# 2. Processes using GPU
nvidia-smi pmon -c 1

# 3. Recent OOM in dmesg
dmesg | grep -i "out of memory" | tail
```

### Fixes

**VRAM exhausted (other process using):**
```bash
# Find big consumer
nvidia-smi pmon -c 1

# Kill (if safe)
kill <PID>

# Or restart your service to release
sudo systemctl restart <other-service>
```

**Model too large for available VRAM:**
- Switch to smaller model (see Whisper/Pathumma sections)

**GPU driver issue:**
```bash
# Check driver
nvidia-smi
# Update if old
sudo apt update && sudo apt install nvidia-driver-560
sudo reboot
```

**CUDA library mismatch:**
```bash
# Verify CUDA visible to Python
source /opt/autosu-studio/.venv/bin/activate
python -c "import torch; print(torch.cuda.is_available(), torch.version.cuda)"
# Should: True 12.1 (or similar)
```

### Verify

```bash
nvidia-smi --query-gpu=memory.free --format=csv,noheader
# Should be > 3000 MiB before job
```

---

## pythainlp Errors

### Symptom

- "pythainlp unavailable"
- "Permission denied: '/home/sj88'"
- Word tokenization produces wrong output

### Diagnosis

```bash
# Test pythainlp
source /opt/autosu-studio/.venv/bin/activate
python -c "
from pythainlp.tokenize import word_tokenize
print(word_tokenize('ทดสอบภาษาไทย', engine='newmm'))
# Should: ['ทดสอบ', 'ภาษาไทย']
"
```

### Fixes

**Permission denied `/home/sj88`:**
```bash
sudo systemctl edit autosu-studio.service
# Add:
[Service]
ReadWritePaths=/opt/autosu-studio /home/sj88
sudo systemctl daemon-reload
sudo systemctl restart autosu-studio.service
```

**pythainlp not installed:**
```bash
source /opt/autosu-studio/.venv/bin/activate
pip install pythainlp
deactivate
sudo systemctl restart autosu-studio.service
```

**Newmm engine missing:**
```bash
source /opt/autosu-studio/.venv/bin/activate
python -c "
from pythainlp.corpus import download
download('corpus_newmm')
"
```

### Verify

```bash
# Submit a Thai job
# Status should be 'done' with proper word boundaries
```

---

## ffmpeg Errors

### Symptom

- "ffmpeg returned non-zero exit code 1"
- "Format not recognised"
- "No such file: subtitles=..."

### Diagnosis

```bash
# 1. ffmpeg version
ffmpeg -version | head -1
# Need: 4.4+

# 2. Test burn manually
ffmpeg -i /tmp/test.mp4 -vf "subtitles=/tmp/test.ass" -c:v libx264 /tmp/out.mp4

# 3. Check fonts (for ASS)
fc-list | grep -i noto
# Should see NotoSansThai
```

### Fixes

**ffmpeg too old:**
```bash
sudo apt update && sudo apt install ffmpeg
```

**Font missing (Thai text shows as boxes):**
```bash
sudo apt install fonts-noto-cjk fonts-noto-core
fc-cache -fv
```

**"No such file" on burn:**
- Job error: the SRT/ASS file doesn't exist when burn runs
- This means ASR succeeded but file write failed
- Check disk: `df -h /opt`
- Check perms: `ls -la /opt/autosu-studio/data/outputs/`

**CUDA encoder not available (tries nvenc, falls back to libx264):**
- OK — this is expected behavior, just slower
- To enable nvenc: `sudo apt install nvidia-cuda-toolkit`

### Verify

```bash
# Burn test
echo "1\n00:00:00,000 --> 00:00:02,000\nทดสอบ" > /tmp/test.srt
ffmpeg -i /opt/autosu-studio/data/uploads/1/test.mp4 \
  -vf "subtitles=/tmp/test.srt:force_style='FontName=Noto Sans Thai'" \
  -c:v libx264 /tmp/test_out.mp4
# Should produce valid MP4
```

---

## M3 / Spellfix Errors

### Symptom

- Spellfix step fails, but job still completes (graceful fallback)
- "M3 API timeout"
- "401 Unauthorized"

### Diagnosis

```bash
# 1. Check .env
grep -E "MINIMAX" /opt/autosu-studio/.env
# Should have: MINIMAX_API_KEY, MINIMAX_BASE_URL, MINIMAX_MODEL

# 2. Test API manually
curl -X POST $MINIMAX_BASE_URL/v1/chat/completions \
  -H "Authorization: Bearer $MINIMAX_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model": "'$MINIMAX_MODEL'", "messages": [{"role": "user", "content": "test"}]}'
```

### Fixes

**API key expired/invalid:**
```bash
# Get new key from https://api.minimax.io dashboard
# Update .env
nano /opt/autosu-studio/.env
sudo systemctl restart autosu-studio.service
```

**Timeout (slow network):**
- Increase timeout in .env:
  ```
  AUTOSU_MINIMAX_TIMEOUT_SEC=120
  ```
- Or disable spellfix in user settings

**API style wrong (M3 vs M2.7):**
- M3 = Anthropic-compat
- M2.7 = OpenAI-compat
- Auto-detect from model name, but if wrong:
  ```
  MINIMAX_API_STYLE=openai  # or anthropic
  ```

### Verify

```bash
# Run a job with spellfix enabled
# Check log for: "M3 spellfix: 24 cues processed"
```

---

## WebSocket Disconnects

### Symptom

- UI shows "Disconnected" badge
- Progress doesn't update real-time
- "Reconnecting..." loops

### Diagnosis

```bash
# 1. Test WS endpoint
wscat -c wss://<prod-domain>/ws/jobs/YOUR_JOB_ID

# 2. Check nginx WS upgrade
grep -A 5 "location /ws" /etc/nginx/sites-enabled/<prod-domain>.*.conf
# Should have:
#   proxy_http_version 1.1;
#   proxy_set_header Upgrade $http_upgrade;
#   proxy_set_header Connection "upgrade";

# 3. Check service logs for WS errors
sudo journalctl -u autosu-studio --since "10 minutes ago" | grep -i websocket
```

### Fixes

**nginx missing WS upgrade headers:**
```bash
# Edit config
sudo nano /etc/nginx/sites-enabled/<prod-domain>.ssl.conf

# Add inside location /ws/ block:
proxy_http_version 1.1;
proxy_set_header Upgrade $http_upgrade;
proxy_set_header Connection "upgrade";
proxy_read_timeout 86400s;  # 24h

sudo nginx -t
sudo systemctl reload nginx
```

**Service crashed:**
```bash
sudo systemctl restart autosu-studio.service
```

**Browser issue:**
- Hard refresh: Ctrl+Shift+R
- Try different browser
- Check DevTools Network tab for WS frames

### Verify

```bash
# In browser DevTools:
# 1. Network → WS → look for "101 Switching Protocols"
# 2. Messages tab should show progress frames
```

---

## Database Errors

### Symptom

- "OperationalError: unable to open database file" (SQLite)
- "Can't connect to MySQL server"
- "Lock wait timeout exceeded"
- "Disk full" in logs

### Diagnosis

```bash
# 1. Test connection
mysql -h <mysql-host> -u autosu -p -e "SELECT 1"

# 2. Check disk
df -h /opt  # app host
df -h /var/lib/mysql  # MySQL host

# 3. Check for locks
mysql -h <mysql-host> -u autosu -p -e "
  SELECT * FROM information_schema.innodb_lock_waits;
"
```

### Fixes

**SQLite permission:**
```bash
sudo chown sj88:sj88 /opt/autosu-studio/data/autosu.db
sudo chmod 644 /opt/autosu-studio/data/autosu.db
sudo systemctl restart autosu-studio.service
```

**MySQL connection refused:**
```bash
# 1. Test network
ping <mysql-host>

# 2. Test port
nc -zv <mysql-host> 3306

# 3. Check MySQL is running on remote
ssh mysql-host "sudo systemctl status mysql"

# 4. Check firewall
ssh mysql-host "sudo ufw status"
```

**MySQL disk full:**
```bash
ssh mysql-host
# Clean old events
mysql -e "DELETE FROM autosu.job_events WHERE ts < NOW() - INTERVAL 30 DAY;"
# Or extend disk
```

**Lock wait timeout:**
```sql
-- Find blocking query
SELECT * FROM information_schema.innodb_lock_waits;

-- Kill blocker
KILL <thread_id>;
```

**DB backend wrong (sqlite→mysql not switched):**
```bash
grep DB_BACKEND /opt/autosu-studio/.env
# Should be: DB_BACKEND=mysql (for production)
```

### Verify

```bash
curl -s https://<prod-domain>/api/dashboard/stats
# Should return valid JSON, not 500 error
```

---

## Frontend Issues

### Symptom

- Blank page
- 404 on static files
- Old version still showing
- i18n not switching

### Diagnosis

```bash
# 1. Check static files are served
curl -sI https://<prod-domain>/static/app.js
# Should: 200 OK

# 2. Check browser cache
# DevTools → Network → "Disable cache" checkbox

# 3. Check nginx config
grep "static" /etc/nginx/sites-enabled/<prod-domain>.*.conf
```

### Fixes

**Static files 404:**
```bash
# Verify files exist
ls -la /opt/autosu-studio/static/

# If missing:
cd /opt/autosu-studio
git pull  # or rsync from dev
sudo systemctl reload nginx
```

**Old version showing (browser cache):**
- User: hard refresh (Ctrl+Shift+R)
- Server: bump cache version (see CACHE section in deploy/nginx config)

**i18n not switching:**
- Check browser console for errors
- Verify `static/i18n.js` loaded
- Clear localStorage: `localStorage.clear()`

**Service worker stuck:**
```bash
# In browser DevTools → Application → Service Workers → Unregister
# Then hard refresh
```

### Verify

```bash
# Open browser, check Network tab:
# - GET /static/app.js → 200
# - GET /api/auth/me → 200 (or 401)
# - WS /ws/jobs/... → 101
```

---

## Performance Issues

### Symptom

- Slow page load (> 3s)
- Slow job processing (> 2x video duration)
- High CPU/RAM usage
- Long upload times

### Diagnosis

```bash
# 1. Check system load
top
htop  # if installed

# 2. Check disk I/O
iostat -x 1 5  # if sysstat installed

# 3. Check job duration
mysql -h <mysql-host> -u autosu -p autosu -e "
  SELECT id, input_filename, input_size,
    TIMESTAMPDIFF(SECOND, started_at, finished_at) AS duration_sec
  FROM jobs
  WHERE status='done'
  ORDER BY finished_at DESC
  LIMIT 10;
"
```

### Fixes

**Slow job (model too large):**
- Switch to smaller model (Pathumma or `small`)

**Slow page load:**
- Check nginx gzip enabled
- Check CDN (Cloudflare) cache hit rate
- Optimize frontend (see web-gotchas-registry)

**Slow uploads:**
- Check network bandwidth: `iperf3 -c <mysql-host>` (or speedtest-cli)
- Use chunked upload (already default)
- Reduce file size before upload (compress video)

**High RAM usage:**
- Worker is single-threaded but models in memory use 2-3 GB
- After job: model stays loaded for 5 min idle, then unloads
- To force unload: `sudo systemctl restart autosu-studio.service`

**High CPU during burn:**
- ffmpeg uses all cores — normal
- If you want to limit: `-threads 2` in ffmpeg call

### Verify

```bash
# Before
mysql ... query above → avg 60s

# After fix
# Avg should drop to 30-40s for typical 30s video
```

---

## Authentication Errors

### Symptom

- 401 Unauthorized
- "Token expired"
- "Invalid signature"

### Diagnosis

```bash
# 1. Decode JWT
echo "<token>" | cut -d. -f2 | base64 -d 2>/dev/null | jq

# 2. Check expiry
date

# 3. Test /me endpoint
curl https://<prod-domain>/api/auth/me -H "Authorization: Bearer <token>"
```

### Fixes

**Token expired:**
- Log out and log back in
- Or hit /api/auth/refresh with refresh token

**Secret rotated (existing tokens invalid):**
- Expected — all users must re-login
- Or: redeploy old secret in .env

**Wrong token format (PAT vs JWT):**
- PAT: `pat_abc123...`
- JWT: `eyJhbGciOi...`
- Make sure you're using the right one

**Cookies not sent (CORS):**
- Set `withCredentials: true` in fetch
- Check nginx `proxy_set_header Cookie $http_cookie;`

### Verify

```bash
# Login again
curl -X POST https://<prod-domain>/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email": "you@example.com", "password": "yourpass"}'
# Should return: {"access_token": "...", "refresh_token": "..."}
```

---

## v1.5.0 Tier 1-3+ Specific Issues

New failure modes introduced or surfaced by the v1.5.0 optimization
chain.  All of these were observed during the bring-up on `sj88ai`.

### `ModuleNotFoundError: No module named 'uvicorn'` after a clean deploy

**Symptom**
- Service in `activating (auto-restart)` loop, journal shows:
  `ModuleNotFoundError: No module named 'uvicorn'`
- `ls .venv/bin/pip*` shows nothing in `.venv/bin/`.

**Diagnosis**
- Ubuntu 26.04 ships Python 3.14 with `ensurepip` **disabled**.
- The auto-deploy pipeline (`scripts/ssh_deploy.py`) did
  `python3 -m venv` and then expected pip to be present.  The first
  venv is created without `pip`, so `pip install` silently fails and
  the venv ends up with binaries but no installer.

**Fix**
- Bootstrap pip via system pip + `--target`:
  ```bash
  pip3 install --target=/opt/autosu-studio/.venv/lib/python3.14/site-packages \
      --upgrade pip wheel setuptools
  ```
- Then proceed with the normal install:
  ```bash
  .venv/bin/python -m pip install -r requirements.txt
  .venv/bin/python -m pip install faster-whisper pythainlp
  .venv/bin/python -m pip install torch transformers accelerate safetensors
                     soundfile librosa sentencepiece
  ```
- See `scripts/deploy_venv.sh` and `scripts/deploy_tier3_install.py` for
  the canonical sequence.

### `sqlite3.OperationalError: duplicate column name: batch_id` on restart

**Symptom**
- Service won't start after a code deploy.
- `init_schema` crashes during the lifespan startup.

**Diagnosis**
- `app/db.py:init_schema()` originally called
  `conn.executescript(SCHEMA_SQL)` which re-ran the entire schema on
  every startup.  The CREATE TABLE uses `CREATE TABLE IF NOT EXISTS`
  so the table is fine, but the follow-up `ALTER TABLE jobs ADD
  COLUMN batch_id` failed because `batch_id` was added on a previous
  start.  v1.5.0 fixed this by iterating statements via
  `_split_statements()` and swallowing `duplicate column` /
  `already exists` / `duplicate key` errors.

**Fix (if on an older version)**
- Delete the DB and let `init_schema` recreate it:
  ```bash
  sudo systemctl stop autosu-studio.service autosu-studio-dev.service
  rm /opt/autosu-studio/data/autosu.db /opt/autosu-studio-dev/data/autosu.db
  sudo systemctl start autosu-studio.service autosu-studio-dev.service
  ```
- Then verify with `curl /healthz` that `db_ok: true`.

### `init_schema` returns "no such column" because dataclass defaults drift

**Symptom**
- `app/services/ratelimit_service.py:76` uses `WHERE user_id = %s` on
  SQLite and crashes with `near "%": syntax error`.
- Or `app/core/autosu_settings.py:from_dict` returns settings with
  `max_syllables_per_line=1` even though the dataclass default is `6`.

**Diagnosis**
- Two separate issues: (a) the `%s` placeholder is a libx64/MySQL
  convention that the engine's `_mysql_translate()` only knows how to
  convert *to* — not the other way around.  SQLite expects `?`.
  (b) `from_dict` had a hard-coded fallback `int(data.get("max_syllables_per_line", 1) or 1)`
  that didn't track the dataclass default.

**Fix (v1.5.0 has these already; for older versions)**
- Rewrite the query to use `?` placeholders:
  ```python
  cnt = conn.execute(
      "SELECT COUNT(*) AS c FROM jobs WHERE user_id = ? AND created_at >= ?",
      (int(user["id"]), since),
  ).fetchone()
  ```
- Or switch the whole app to MySQL.
- For `max_syllables_per_line`, delete the persisted settings file
  (`data/autosu_settings.json`) so the dataclass defaults are reloaded:
  ```bash
  rm /opt/autosu-studio/data/autosu_settings.json
  sudo systemctl restart autosu-studio.service
  ```

### Job still loads `large-v3` even though `APP_WHISPER_MODEL=medium`

**Symptom**
- Job events: `loading faster-whisper model=large-v3 device=cuda`
  despite `APP_WHISPER_MODEL=medium` in `.env`.

**Diagnosis**
- `app/config.py` was missing `env_prefix="APP_"` in `SettingsConfigDict`,
  so pydantic-settings was looking for a field called `MODEL_NAME` (not
  `APP_MODEL_NAME`).
- A second bug: the field was named `whisper_model` while the engine
  read `settings.model_name`.  Both bugs were fixed in v1.5.0.

**Fix**
- Upgrade to v1.5.0 (or set `APP_WHISPER_MODEL=large-v3` to opt in to
  large-v3 explicitly, since the engine maps `large` → `large-v3`).

### `[h264_nvenc @ ...] Undefined constant 'fastdecode'`

**Symptom**
- ffmpeg fails to start the encoder:
  `Unable to parse option value "fastdecode"`, `Error setting option tune`.
- The engine falls back to libx264 (which is slow on CPU).

**Diagnosis**
- `fastdecode` is a libx264 / x264 tune value.  `h264_nvenc` (NVENC
  hardware encoder) does not accept it — it has its own
  preset-only quality/speed knob.  The engine was passing `-tune
  fastdecode` to NVENC.

**Fix (v1.5.0)**
- For NVENC, only emit `-preset` (no `-tune`).
- Override via env: `APP_BURN_NVENC_PRESET=p1` (or p2…p7).
- The benchmark `scripts/test_burn_approaches.py` lets you compare
  p1 / p2 / p4 / ultrafast on your hardware.

### `CUDNN_BACKEND_TENSOR_DESCRIPTOR cudnnFinalize failed`

**Symptom**
- Job log:
  `[AutoSu] pathumma cue chunking failed: CUDNN_BACKEND_TENSOR_DESCRIPTOR cudnnFinalize failed...`
- But the ASR itself succeeded (the chunking wraps the pathumma result
  post-inference).

**Diagnosis**
- pythainlp's `newmm` engine uses torch internally.  During teardown,
  torch's CUDNN backend sometimes raises a finalise error even though
  the actual inference completed correctly.  v1.5.0 catches this and
  falls back to per-segment cues (no per-chunk grouping) so the job
  still completes.

**Fix (v1.5.0)**
- No action needed — the fallback produces 8–16 cues for a 23 s clip
  which is much more readable than the previous 1-syllable-per-cue
  default.  If you want to silence the warning entirely, set
  `APP_DISABLE_PATHUMMA=1` to fall back to faster-whisper (slightly
  less accurate on Thai but no CUDNN teardown error).

### `pydantic_settings` doesn't read my `APP_*` env vars

**Symptom**
- New env vars in `.env` like `APP_WHISPER_MODEL=medium` are ignored.
- Defaults from `app/config.py` always win.

**Diagnosis**
- The pydantic-settings `SettingsConfigDict` was missing
  `env_prefix="APP_"`.  Without it, pydantic-settings looks up
  `MODEL_NAME`, `AUTH_SECRET`, etc. (the field name upper-cased).

**Fix (v1.5.0)**
- `app/config.py` now declares
  `SettingsConfigDict(env_prefix="APP_", ...)`.
- For an older version, rename your env vars to drop the `APP_` prefix.

### `init_schema` reports "no such table" then exits

**Symptom**
- Service starts, then immediately dies with
  `sqlite3.OperationalError: no such table: jobs`.

**Diagnosis**
- `data/` is missing or has the wrong owner.  `init_schema` runs
  `CREATE TABLE IF NOT EXISTS …` against the path in `APP_DB_PATH`
  but the path is unwritable for the `sj88` user.

**Fix**
```bash
sudo chown -R sj88:sj88 /opt/autosu-studio/data
mkdir -p /opt/autosu-studio/data
sudo systemctl restart autosu-studio.service
```

### `ModuleNotFoundError: No module named 'pythainlp' / 'faster_whisper' / 'torch'`

**Symptom**
- `init_schema` succeeds, but on first ASR job:
  `ModuleNotFoundError: No module named 'pythainlp'`.

**Fix**
- Run `scripts/deploy_tier3_install.py` on both instances, or manually:
  ```bash
  .venv/bin/python -m pip install \
    faster-whisper nvidia-cublas-cu12 nvidia-cuda-runtime-cu12 nvidia-cudnn-cu12 \
    pythainlp torch transformers accelerate safetensors soundfile librosa \
    sentencepiece
  ```
- Tier 1+ needs only `faster-whisper` + `nvidia-*` + `pythainlp`.
  Tier 3+ additionally needs `torch` + `transformers` + `accelerate` +
  `safetensors` + `soundfile` + `librosa` + `sentencepiece` (for
  Pathumma).  `librosa` is only used by pythainlp's newmm tokenizer
  via torch.

---

## Related Documents

- **ARCHITECTURE.md** — System overview
- **DATABASE.md** — Schema, queries
- **RUNBOOK.md** — Day-to-day ops
- **CHANGELOG.md** — Version history
- **CONTRIBUTING.md** — Code style

## Related Documents

- **ARCHITECTURE.md** — System overview
- **DATABASE.md** — Schema, queries
- **RUNBOOK.md** — Day-to-day ops
- **CHANGELOG.md** — Version history
- **CONTRIBUTING.md** — Code style
